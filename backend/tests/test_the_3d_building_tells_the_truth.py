"""What a person is told and shown about the 3D building must be true (lib/plan_model3d.py):
  - a door's size is what the drawings PRINT for it, never the gap measured between two lines;
  - where an architect's plain wall and an engineer's strong wall stand in one place, one wall is there: the strong one;
  - how many doors the drawing marks is known, floor by floor, so a floor with most of its doors missing can say so;
  - a cellar, a sub-cellar and a basement are different floors, called what the drawings call them;
  - one stray part far away does not stretch the ground the building stands on.
Synthetic rows only."""
import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import plan_model3d as M  # noqa: E402
import test_plan_model3d as T  # noqa: E402


def door(a0=400.0, w=36.0, c=109.0, **kw):
    """A door in the long wall along the top of the plan (18 points a foot: 1.5 points an inch)."""
    return dict({"kind": "door", "axis": "h", "c": c, "t": 18.0, "a0": a0, "a1": a0 + w * 1.5, "frame_deg": 0.0, "hinge": "a0", "swing_side": 1,
                 "open_deg": 80.0, "width_in": w, "leaves": 1, "swing": "drawn"}, **kw)


def window(a0=800.0, w=60.0, c=109.0):
    return {"kind": "window", "axis": "h", "c": c, "t": 18.0, "a0": a0, "a1": a0 + w * 1.5, "frame_deg": 0.0, "width_in": w}


def page_row(level="FLOOR_2", doors=(), windows=(), openings=(), **kw):
    pid, sn, title = T.PAGES[level]
    return dict({"record_type": M.RECORD_DOORS, "track": "filed", "page_id": pid, "sheet_number": sn, "sheet_title": title, "level": level,
                 "doors": list(doors), "windows": list(windows), "openings": list(openings)}, **kw)


def tag(label, x, y, level="FLOOR_2", family="DOOR SCHEDULE", track="filed", status="resolved"):
    pid, sn, _t = T.PAGES[level]
    return {"record_type": "glyph", "page_id": pid, "sheet_number": sn, "label": label, "glyph_status": status,
            "payload": {"kind": "opening", "track": track, "family": family, "label_at": [x, y], "symbol_at": [x, y]}}


def schedule(sizes, name="DOOR SCHEDULE", tier="text_layer", sheet="A-9"):
    return {"name": name, "tier": tier, "sheet_number": sheet, "sizes": sizes, "marks": sorted(sizes)}


def build(door_rows=(), tags=(), schedules=(), extra_walls=(), structure=(), level=T.LEVELS, regs=None):
    W, S, K, A = T.rows()
    return M.build_track("filed", wall_rows=W + list(extra_walls), structure_rows=S + list(structure), stack_rows=K, area_rows=A,
                         level_record=level, registrations=regs or T.REGS, door_rows=list(door_rows),
                         opening_rows=list(tags), opening_schedules=list(schedules))


def the(m, kind):
    (e,) = [e for e in m["elements"] if e["kind"] == kind]
    return e


class ADoorsSize(unittest.TestCase):
    def test_a_gap_measured_off_the_lines_is_never_handed_on_as_a_size(self):
        e = the(build([page_row(doors=[door(w=40.0)])]), "door")
        self.assertNotIn("width_in", e)
        self.assertNotIn("size_w_in", e)

    def test_the_size_printed_beside_the_door_is_its_size(self):
        e = the(build([page_row(doors=[door(w=34.2, width_label_in=36.0, height_in=84.0)])]), "door")
        self.assertEqual((e["size_w_in"], e["size_h_in"], e["size_from"], e["size_sheet"]), (36.0, 84.0, "beside", "A-2"))

    def test_a_tag_beside_the_door_and_its_schedule_row_give_the_size(self):
        d = door(w=40.0)
        e = the(build([page_row(doors=[d])], [tag("D30", 430, 121)], [schedule({"D30": [30.0, 80.0]})]), "door")
        self.assertEqual((e["size_w_in"], e["size_h_in"], e["size_from"], e["door_type"], e["size_sheet"]), (30.0, 80.0, "schedule", "D30", "A-9"))

    def test_a_tag_whose_row_is_not_read_gives_no_size(self):
        for sch in ([], [schedule({"X1": [30.0, 80.0]})], [schedule({"D30": [30.0, 80.0]}, tier="ocr_freeform")],
                    [schedule({"D30": [30.0, 80.0]}), schedule({"D30": [36.0, 80.0]}, sheet="A-8")]):
            e = the(build([page_row(doors=[door(w=40.0)])], [tag("D30", 430, 121)], sch), "door")
            self.assertNotIn("size_w_in", e, sch)
            self.assertEqual(e["door_type"], "D30")

    def test_two_printed_sizes_that_disagree_are_both_handed_on(self):
        d = door(w=34.2, width_label_in=36.0, height_in=84.0)
        e = the(build([page_row(doors=[d])], [tag("D30", 430, 121)], [schedule({"D30": [30.0, 84.0]})]), "door")
        self.assertEqual((e["size_w_in"], e["size_from"], e["size_other_w_in"], e["size_other_h_in"]), (36.0, "beside", 30.0, 84.0))
        same = the(build([page_row(doors=[d])], [tag("D36", 430, 121)], [schedule({"D36": [36.0, 84.0]})]), "door")
        self.assertNotIn("size_other_w_in", same)

    def test_a_tag_belongs_to_one_door_the_nearest(self):
        two = [door(a0=400.0, w=36.0), door(a0=470.0, w=36.0)]
        m = build([page_row(doors=two)], [tag("D30", 498, 120)], [schedule({"D30": [30.0, 80.0]})])
        got = [e.get("size_w_in") for e in sorted((e for e in m["elements"] if e["kind"] == "door"), key=lambda e: e["id"])]
        self.assertEqual(got, [None, 30.0])
        far = the(build([page_row(doors=[door()])], [tag("D30", 430, 300)], [schedule({"D30": [30.0, 80.0]})]), "door")
        self.assertNotIn("door_type", far)

    def test_two_tags_as_near_as_each_other_name_nothing(self):
        e = the(build([page_row(doors=[door()])], [tag("D30", 420, 121), tag("D36", 434, 121)],
                      [schedule({"D30": [30.0, 80.0], "D36": [36.0, 80.0]})]), "door")
        self.assertNotIn("door_type", e)

    def test_a_window_tag_never_sizes_a_door_and_a_window_takes_its_own(self):
        m = build([page_row(doors=[door()], windows=[window()])], [tag("W1", 427, 121, family="WINDOW SCHEDULE"), tag("W1", 845, 121, family="WINDOW SCHEDULE")],
                  [schedule({"W1": [60.0, 62.0]}, name="WINDOW SCHEDULE")])
        self.assertNotIn("size_w_in", the(m, "door"))
        (w,) = [e for e in m["elements"] if e["kind"] == "wall" and e["status"] == "window"]
        self.assertEqual((w["size_w_in"], w["size_h_in"], w["size_from"]), (60.0, 62.0, "schedule"))
        self.assertNotIn("width_in", w)


class AStrongWallWins(unittest.TestCase):
    def shear(self, rect, element="shear_wall", i=7):
        x0, y0, x1, y1 = rect
        s = T.post(i, "FLOOR_2", [[x0, y0], [x1, y0], [x1, y1], [x0, y1]])
        s.update(element=element, label=f"S-2 {element}", _id=f"sw{i}")
        return s

    def plain(self, m, js=None):
        return [e for e in m["elements"] if e["kind"] == "wall" and e["level"] == "FLOOR_2" and e["id"].endswith("w9FLOOR_2filed")]

    def width(self, m, ident):
        js, _b = M.read_glb(m["glb"])
        (n,) = [n for n in M.element_nodes(js) if n["extras"]["id"] == ident]
        lo, hi = M.node_bounds(js, n)
        return round(float(lo[0]), 2), round(float(hi[0]), 2)

    def test_a_plain_wall_in_the_same_place_as_a_strong_one_is_not_drawn(self):
        for element in ("shear_wall", "bearing_wall"):
            m = build(extra_walls=[T.wall(9, "FLOOR_2", (300, 400, 600, 418))], structure=[self.shear((300, 400, 600, 418), element)])
            self.assertEqual(self.plain(m), [], element)
            self.assertEqual(m["rows"]["walls"]["drawn"] + m["rows"]["walls"]["refused"], m["rows"]["walls"]["rows"])
            (why,) = [r["why"] for r in m["refused_detail"] if r["id"].endswith("w9FLOOR_2filed")]
            self.assertIn("drawn once", why)
            # it IS on the picture, as the strong wall: it is not among the parts a person is told are not shown
            self.assertEqual([r for r in m["refused"] if "wall" in r["what"]], [], element)

    def test_a_wall_read_twice_is_drawn_once_and_not_told_as_missing(self):
        m = build(extra_walls=[T.wall(9, "FLOOR_2", (300, 400, 600, 418)), T.wall(10, "FLOOR_2", (310, 400, 590, 418))])
        self.assertEqual(len([r for r in m["refused_detail"] if "not drawn twice" in r["why"]]), 1)
        self.assertEqual([r for r in m["refused"] if "wall" in r["what"]], [])
        self.assertEqual(m["rows"]["walls"]["drawn"] + m["rows"]["walls"]["refused"], m["rows"]["walls"]["rows"])

    def test_the_plain_wall_is_kept_where_the_strong_one_does_not_cover_it(self):
        m = build(extra_walls=[T.wall(9, "FLOOR_2", (300, 400, 780, 418))], structure=[self.shear((300, 400, 600, 418))])
        (e,) = self.plain(m)
        x0, x1 = self.width(m, e["id"])
        self.assertAlmostEqual(x1 - x0, 10.0, places=1)                 # 180 points at 18 a foot: only the rest of it

    def test_the_finish_on_a_strong_wall_is_not_a_second_wall(self):
        # the plain wall is an inch or two thicker each side: two skins either side of the strong wall would hide it
        m = build(extra_walls=[T.wall(9, "FLOOR_2", (300, 397, 600, 421))], structure=[self.shear((300, 400, 600, 418))])
        self.assertEqual(self.plain(m), [])

    def test_a_wall_across_it_or_beside_it_stays_whole(self):
        for rect in ((440, 418, 449, 600), (300, 421, 600, 430)):
            m = build(extra_walls=[T.wall(9, "FLOOR_2", rect)], structure=[self.shear((300, 400, 600, 418))])
            (e,) = self.plain(m)
            x0, x1 = self.width(m, e["id"])
            self.assertAlmostEqual(x1 - x0, (rect[2] - rect[0]) / 18.0, places=1, msg=str(rect))

    def test_a_wall_that_runs_through_a_strong_one_is_cut_there_and_no_more(self):
        m = build(extra_walls=[T.wall(9, "FLOOR_2", (440, 300, 449, 600))], structure=[self.shear((300, 400, 600, 418))])
        self.assertEqual(len(self.plain(m)), 1)

    def test_on_another_floor_nothing_changes(self):
        m = build(extra_walls=[T.wall(9, "FLOOR_3", (300, 400, 600, 418))], structure=[self.shear((300, 400, 600, 418))])
        self.assertEqual(len([e for e in m["elements"] if e["id"].endswith("w9FLOOR_3filed")]), 1)

    def test_a_strong_wall_drawn_askew_wins_too(self):
        s = self.shear((0, 0, 1, 1))
        s["polygon_a"] = [[300, 400], [600, 460], [596, 478], [296, 418]]
        w = T.wall(9, "FLOOR_2", (296, 400, 600, 478))
        w["payload"]["quads"] = [[[300, 400], [600, 460], [596, 478], [296, 418]]]
        self.assertEqual(self.plain(build(extra_walls=[w], structure=[s])), [])


class HowManyDoorsTheDrawingMarks(unittest.TestCase):
    def test_the_marks_and_the_doors_drawn_are_counted_floor_by_floor(self):
        tags = [tag("B", 430 + 60 * i, 121) for i in range(8)] + [tag("B", 430, 121)] + [tag("W1", 900, 121, family="WINDOW SCHEDULE")]
        m = build([page_row(doors=[door()])], tags)
        self.assertEqual(m["door_marks"], [{"level": "FLOOR_2", "marked": 8, "drawn": 1}])      # the same mark twice is one
        self.assertEqual(M.summary({"filed": m}, "p")["tracks"][0]["door_marks"], m["door_marks"])

    def test_a_plan_of_several_floors_counts_on_each_and_another_set_never(self):
        row = page_row(doors=[door()], typical_levels=["2", "3"])
        m = build([row], [tag("B", 430, 121), tag("B", 700, 121), tag("B", 900, 121, track="post_co")])
        self.assertEqual([(q["level"], q["marked"], q["drawn"]) for q in m["door_marks"]], [("FLOOR_2", 2, 1), ("FLOOR_3", 2, 1)])


BELOW = {"record_type": "levels", "sheet_number": "A-900.00", "payload": {"why": None, "levels": [
    {"name": "SUB-CELLAR", "token": None, "elevation_ft": 76.0},
    {"name": "CELLAR", "token": "CELLAR", "elevation_ft": 88.0},
    {"name": "FIRST FLOOR", "token": "FLOOR_1", "elevation_ft": 100.0},
    {"name": "SECOND FLOOR", "token": "FLOOR_2", "elevation_ft": 112.5},
    {"name": "THIRD FLOOR", "token": "FLOOR_3", "elevation_ft": 125.0},
    {"name": "ROOF", "token": "ROOF", "elevation_ft": 137.5}]}}


class FloorsBelowTheGround(unittest.TestCase):
    def m(self, sheets, levels=BELOW):
        walls, regs = [], []
        for i, (title, stored) in enumerate(sheets):
            w = copy.deepcopy(T.wall(20 + i, "FLOOR_1", (100, 100, 1180, 118)))
            w.update(page_id=f"q{i}", sheet_number=f"A-0{i}", sheet_title=title)
            w["payload"]["floor"] = stored
            walls.append(w)
            regs.append(dict(T.reg("FLOOR_1"), page_id=f"q{i}", sheet_number=f"A-0{i}"))
        return build(extra_walls=walls, level=levels, regs=T.REGS + regs)

    def test_a_cellar_and_a_sub_cellar_are_two_floors_with_their_own_names(self):
        m = self.m([("SUB-CELLAR PLAN", None), ("CELLAR PLAN", "CELLAR")])
        self.assertEqual([(q["level"], q["label"]) for q in m["level_coverage"]["shown"]][:3],
                         [("SUB_CELLAR", "Sub-cellar"), ("CELLAR", "Cellar"), ("FLOOR_1", "1st Floor")])

    def test_a_cellar_and_a_basement_printed_apart_stay_apart(self):
        lv = copy.deepcopy(BELOW)
        lv["payload"]["levels"][0].update(name="CELLAR", token="CELLAR")
        lv["payload"]["levels"][1].update(name="BASEMENT", token="CELLAR")
        m = self.m([("CELLAR PLAN", "CELLAR"), ("BASEMENT PLAN", "CELLAR")], lv)
        self.assertEqual([(q["level"], q["label"]) for q in m["level_coverage"]["shown"]][:2], [("CELLAR", "Cellar"), ("BASEMENT", "Basement")])

    def test_one_floor_under_the_ground_is_called_what_the_section_prints(self):
        lv = copy.deepcopy(BELOW)
        del lv["payload"]["levels"][0]
        lv["payload"]["levels"][0].update(name="BASEMENT")
        for title in ("BASEMENT PLAN", "CELLAR PLAN"):                   # the sheet may use the other word: there is only one such floor
            m = self.m([(title, "CELLAR")], lv)
            self.assertEqual(m["level_coverage"]["shown"][0], {"level": "BASEMENT", "label": "Basement"}, title)

    def test_a_sub_cellar_mark_with_no_plan_is_still_not_called_a_missing_floor(self):
        m = self.m([("CELLAR PLAN", "CELLAR")])
        self.assertNotIn("SUB_CELLAR", [q["level"] for q in m["level_coverage"]["missing"]])


class OneStrayPart(unittest.TestCase):
    def test_a_wall_read_far_away_does_not_move_the_ground_the_building_stands_on(self):
        want = build()["outline_ft"]
        m = build(extra_walls=[T.wall(9, "FLOOR_1", (6000, 5000, 6100, 5010))])
        for k in ("x0", "x1", "z0", "z1"):
            self.assertAlmostEqual(m["outline_ft"][k], want[k], places=3)
        self.assertEqual(len([e for e in m["elements"] if e["id"].endswith("w9FLOOR_1filed")]), 1)      # it is still in the file, and named

    def test_a_second_building_on_the_plan_is_no_stray(self):
        walls = [T.wall(30 + i, "FLOOR_1", (2600, 100 + 60 * i, 3000, 110 + 60 * i)) for i in range(6)]
        self.assertGreater(build(extra_walls=walls)["outline_ft"]["x1"], build()["outline_ft"]["x1"] + 80)


class ThePlanPicturesGround(unittest.TestCase):
    def test_an_upper_floor_that_reaches_past_the_ground_floor_is_whole_in_its_picture(self):
        m = build(extra_walls=[T.wall(9, "FLOOR_2", (1180, 300, 1400, 309))])
        self.assertAlmostEqual(m["outline_ft"]["x1"], 60.0, places=1)
        self.assertGreater(m["plan_ft"]["x1"], 70.0)
        from lib import plan_floor_picture as F
        self.assertTrue(all(p["core_ft"]["x1"] > 71.0 for p in F.placements(dict(m, registrations=T.REGS))))

    def test_a_stray_part_does_not_stretch_it(self):
        m = build(extra_walls=[T.wall(9, "FLOOR_2", (6000, 5000, 6100, 5010))])
        self.assertLess(m["plan_ft"]["x1"], 65.0)


class AStairThatMayGoHigher(unittest.TestCase):
    """The floor above has no plan in the model: how far the stair is drawn is not how far it goes, and the drawings that show it are not
    all of them."""

    def stairs(self, *floors, plans):
        boxes = {"FLOOR_1": T.F1_BOX, "FLOOR_2": T.f2_box(), "FLOOR_3": T.F1_BOX}
        W, S, K, A = T.rows()
        only = lambda rows: [r for r in rows if any(T.PAGES[lv][0] in str(r) for lv in plans)]      # noqa: E731
        return [e for e in M.build_track("filed", wall_rows=only(W), structure_rows=only(S), stack_rows=only(K),
                                         area_rows=only(A) + [T.stair_label(1, lv, boxes[lv]) for lv in floors],
                                         level_record=T.LEVELS, registrations=[r for r in T.REGS if r["level"] in plans])["elements"]
                if e["kind"] == "stair"]

    def test_it_says_so_when_the_floor_above_has_no_plan(self):
        (e,) = self.stairs("FLOOR_1", "FLOOR_2", plans=("FLOOR_1", "FLOOR_2"))
        self.assertEqual((e["run_to"], e.get("run_open")), ("FLOOR_2", True))

    def test_it_says_nothing_when_the_floor_above_has_a_plan_and_no_stair(self):
        (e,) = self.stairs("FLOOR_1", "FLOOR_2", plans=("FLOOR_1", "FLOOR_2", "FLOOR_3"))
        self.assertNotIn("run_open", e)


class WhatIsLeftOut(unittest.TestCase):
    def left(self, m):
        return {(r["what"], r["why"]) for r in m["refused"]}

    def test_every_door_and_window_of_a_sheet_that_does_not_fit_is_counted(self):
        regs = [T.reg("FLOOR_1", base=True), T.reg("FLOOR_2", dx=18.0, dy=-9.0), T.reg("FLOOR_3", usable=False, refused="no match")]
        m = build([page_row("FLOOR_3", doors=[door(a0=a) for a in (300.0, 400.0, 500.0)], windows=[window(), window(a0=1000.0)])], regs=regs)
        what = {w for w, _y in self.left(m)}
        self.assertIn("3 door on A-3", what)
        self.assertIn("2 window on A-3", what)

    def test_a_wall_of_a_structural_drawing_that_does_not_fit_says_that(self):
        s = T.post(9, "FLOOR_2", [[300, 300], [400, 300], [400, 306], [300, 306]])
        s.update(element="wall", placement="refused", refused="registration not confident")
        (why,) = [y for w, y in self.left(build(structure=[s])) if "wall" in w]
        self.assertIn("not placed on the architectural plan", why)


class ARowOfFittingsIsNoWall(unittest.TestCase):
    """Mailboxes, lockers and shelves are drawn as small equal pieces, evenly spaced. No room is a foot and a half wide."""

    def row(self, n=6, step=24.0, w=1.2, d=4.0, off=0.0):
        return [T.wall(20 + i, "FLOOR_2", (400 + i * step + (off if i == 2 else 0), 300, 400 + i * step + w + (off if i == 2 else 0), 300 + d),
                       status="untyped", typ=None) for i in range(n)]

    def drawn(self, extra):
        base = len([e for e in build()["elements"] if e["kind"] == "wall"])
        m = build(extra_walls=extra)
        return len([e for e in m["elements"] if e["kind"] == "wall"]) - base, m

    def test_the_row_is_not_drawn_and_not_missing(self):
        n, m = self.drawn(self.row())
        self.assertEqual(n, 0)
        self.assertEqual(len([r for r in m["refused_detail"] if "evenly spaced" in r["why"]]), 6)
        self.assertFalse([r for r in m["refused"] if "evenly spaced" in r["why"]])

    def test_the_same_along_the_other_way(self):
        rows = self.row()
        for r in rows:
            x0, y0, x1, y1 = r["payload"]["rect"]
            r["payload"].update(rect=[y0, x0, y1, x1], pieces=[[y0, x0, y1, x1]])
        self.assertEqual(self.drawn(rows)[0], 0)

    def test_what_is_not_that_stays(self):
        for rows, why in ((self.row(n=4), "four pieces are not a row"), (self.row(off=6.0), "not evenly spaced"),
                          (self.row(step=60.0), "room to walk between them"), (self.row(d=30.0), "long enough to be a wall")):
            self.assertEqual(self.drawn(rows)[0], len(rows), why)

    def test_a_wall_the_drawing_gives_a_type_stays(self):
        rows = self.row()
        for r in rows:
            r.update(status="typed")
            r["payload"]["wall_type"] = "P1"
        self.assertEqual(self.drawn(rows)[0], 6)


class PlainWords(unittest.TestCase):
    def test_no_reason_uses_a_draftsmans_words(self):
        why = [{"payload": {"kind": "refused", "why": "no wall layer"}}]
        said = " ".join(r["what"] + ": " + r["why"] for r in M.not_drawn({"shear wall": 1}, why, [], []))
        for word in ("layer", "read into", "model", "structural"):
            self.assertNotIn(word, said)
        self.assertIn("room walls", said.lower())


if __name__ == "__main__":
    unittest.main()
