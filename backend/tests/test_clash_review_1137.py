"""Independent review of PR #1137: each defect is tested over its shape space, not on one drawing."""
from __future__ import annotations

import itertools
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from lib import plan_clash as C  # noqa: E402
from lib import plan_clash_concrete as X  # noqa: E402
from lib import plan_structure_vs_arch as V  # noqa: E402


class GatePrecedence(unittest.TestCase):
    """#5: a row labelled for a floor its plan's title does not name is refused AND dropped, whatever its pair says."""

    def test_a_refused_row_is_not_kept_and_the_redraw_still_is(self):
        a4 = {"page_id": "A4", "sheet_number": "A-104", "sheet_title": "4TH FLOOR PLAN"}
        s5 = {"page_id": "S5", "sheet_number": "S-205", "sheet_title": "5TH FLOOR FRAMING PLAN"}
        sq = [[0, 0], [20, 0], [20, 20], [0, 20]]
        bad = {"track": "filed", "level": "FLOOR_5", "element": "column", "tag": "C1", "s_sheet": s5, "a_sheet": a4, "polygon_a": sq,
               "attrs": {"material": "concrete", "drawn_as": "at_level"}, "registration": {}}
        redraw = {"track": "filed", "level": "4", "element": "column", "tag": None, "s_sheet": {"page_id": "SL4"}, "a_sheet": a4,
                  "polygon_a": [[100, 100], [120, 100], [120, 120], [100, 120]],
                  "attrs": {"material": "concrete", "drawn_as": "at_level", "source": X.REDRAW_SOURCE}, "registration": {}}
        g = X.gate([bad, redraw], [], [], [a4, s5])
        self.assertTrue(g["refused"])
        self.assertFalse(any(r is bad for r in g["structure"]))
        self.assertTrue(any(r is redraw for r in g["structure"]))


if __name__ == "__main__":
    unittest.main()


def _core_with_door(tag, kind="door", labels_printed=False, exit_=False, opening=False):
    """A solid structural wall with a gap in the architect's concrete and a door (or opening) drawn in the gap; no size label unless asked."""
    ppi = 1.125
    wall = {"polygon_a": [[0, 0], [240, 0], [240, 9], [0, 9]], "element": "shear_wall"}
    bodies = []
    for x0, x1 in ((0, 98), (143, 240)):
        poly = [[x0, 0], [x1, 0], [x1, 9], [x0, 9]]
        mr = V.min_rect(poly)
        bodies.append({"polygon": poly, "rect": mr, "short_in": mr["short"] / ppi, "long_in": mr["long"] / ppi})
    lim = V.limits({"max_in": 0.5}, ppi)
    door = {"axis": "h", "a0": 98.0, "a1": 143.0, "c": 4.5, "t": 9.0, "frame_deg": 0.0, "hinge": "a0", "swing_side": 1, "width_in": 40.0,
            "kind": "opening" if opening else "door", "_tag": {"tag": tag, "exit": exit_}}
    arch = {"doors": [door], "windows": [], "stall_cells": [], "stalls": [], "apartments": [], "door_labels": []}
    c = V.compare_core([wall], bodies, lim, ppi, arch["door_labels"])
    c["hits"] = V.hits_of(c, arch, ppi)
    return c


class CoreDoorStatus(unittest.TestCase):
    """#1: a door through a solid core wall is a flag whether the set prints sizes, tags, or nothing: decided from the hits."""

    def test_every_way_a_door_can_be_marked_gives_the_same_status_as_for_a_column(self):
        for tag, exit_, opening in itertools.product((None, "D12", "F2"), (False, True), (False, True)):
            c = _core_with_door(tag, exit_=exit_, opening=opening)
            hits = [h["what"] for h in c["hits"]]
            self.assertTrue(set(hits) & {"door", "exit door", "opening"}, (tag, exit_, opening, hits))
            core = {"element": "shear_wall_core", "stretches": c["stretches"], "hits": c["hits"]}
            col = {"element": "column", "hits": c["hits"]}
            self.assertEqual(X._plan_status(core), "flag", (tag, exit_, opening))
            self.assertEqual(X._plan_status(core), X._plan_status(col))

    def test_a_core_with_no_door_hit_and_no_size_label_is_a_plan_difference(self):
        core = {"element": "shear_wall_core", "stretches": [{"side": "structural_only", "door_labels": []}], "hits": [{"what": "room"}]}
        self.assertEqual(X._plan_status(core), "plan_difference")

    def test_the_item_for_a_tag_only_door_says_the_door_and_ranks_first(self):
        c = _core_with_door("D12")
        it = {"kind": V.KIND, "element": "shear_wall_core", "floors": ["FLOOR_1"], "differences": c["differences"], "sheets": {"architectural": "A-201"},
              "thickness_in": 8.0, "stretches": c["stretches"], "place": "by Stair", "marks": None, "notes": [], "note_text": None, "hits": c["hits"],
              "rank": -1, "per_floor": [], "limits": {}, "note": "n", "polygons": {}, "picture": {"a_sheet": {"page_id": "A1"}, "box": [0, 0, 1, 1]}}
        it["pictures"] = [it["picture"]]
        it["sentence"] = V._core_first(it)
        it["detail"] = V._core_detail(it)
        v = X.plan_difference_views({"applicable": True, "items": [it], "minor": []}, "filed", None)
        self.assertEqual(v[0]["status"], "flag")
        self.assertIn("D12", " ".join(v[0]["story"]))
        self.assertIn("door", v[0]["title"].lower())


class OpeningWithoutReadSize(unittest.TestCase):
    """#2: an opening is a drawn rectangle; whether its printed size could be read only refines it, it never downgrades a real crossing."""

    PPI = 1.125
    WALL = [[0, 0], [13.5, 0], [13.5, 200], [0, 200]]           # 12 in thick

    def _entry(self, cx, w_pt, h_pt, confirmed):
        cy = 100.0
        corners = [[cx - w_pt / 2, cy - h_pt / 2], [cx + w_pt / 2, cy - h_pt / 2], [cx + w_pt / 2, cy + h_pt / 2], [cx - w_pt / 2, cy + h_pt / 2]]
        t = {"footprint_arch": {"type": "rect", "x": cx, "y": cy, "polygon": corners, "size_confirmed": confirmed}}
        return X.vertical_entry(t, self.WALL, self.PPI, {"residual_in": 1.0})

    def test_the_unread_size_never_makes_a_deep_crossing_within_tolerance(self):
        for cx, w in itertools.product((-30.0, -10.0, 0.0, 6.0, 13.5, 18.0, 25.0, 60.0), (10.0, 30.0, 54.0, 90.0)):
            a, b = self._entry(cx, w, 27.0, True), self._entry(cx, w, 27.0, False)
            self.assertEqual(a is None, b is None, (cx, w))
            if a is None:
                continue
            self.assertEqual(a["within_tolerance"], b["within_tolerance"], (cx, w, a, b))
            self.assertEqual(a["overlap_in"], b["overlap_in"], (cx, w))
            self.assertEqual(b["size_confirmed"], False)

    def test_a_deep_crossing_with_the_centre_outside_is_a_flag_when_the_size_is_unread(self):
        e = self._entry(18.0, 54.0, 27.0, False)
        self.assertFalse(e["within_tolerance"])
        self.assertGreater(e["overlap_in"], 10.0)


def _riser_item(fl, status, page, x=100.0, tag="wall", frame=None, run=False, pts=None):
    geo = {"source": "run" if run else "riser", "element": "shear_wall", "whats": [] if run else ["riser"], "c": [x, 100.0], "n": 2,
           "kinds": ["sanitary"], "run_pts": pts or [], "riser_pts": [] if run else [(x, 100.0)], "labels": [], "sleeve_sizes": [],
           "tag": tag, "sides": {"kind": None, "by": []}}
    it = {"_geo": geo, "status": status, "floor": fl, "track": "filed", "id": f"id-{fl}-{tag}-{'r' if run else 'p'}", "a_sheet_no": f"A-20{fl}",
          "crop": {"page_id": page, "box": [0, 0, 10, 10], "status_of_this_floor": status, "member": frame},
          "spot": {"floor": fl}, "evidence": {}, "approval": None}
    if frame:
        it["frame"] = {"polygon_a": frame, "label": tag}
    return it


class PlaceCrop(unittest.TestCase):
    """#3: the merged place's picture is the flagged member's, whichever floor it is on."""

    def test_the_picture_is_the_flagged_floors_for_every_position_of_the_flag(self):
        for flagged in itertools.product((False, True), repeat=3):
            if not any(flagged):
                continue
            items = [_riser_item(str(f), "flag" if flagged[f - 1] else "within_tolerance", f"pg{f}") for f in (1, 2, 3)]
            out = X.merge_places(items, C.floors_words)
            self.assertEqual(len(out), 1)
            self.assertEqual(out[0]["status"], "flag")
            self.assertEqual(out[0]["crop"]["status_of_this_floor"], "flag", flagged)
            self.assertIn(out[0]["crop"]["page_id"], {f"pg{f}" for f in (1, 2, 3) if flagged[f - 1]})


W1 = [[90, 80], [99, 80], [99, 140], [90, 140]]
W2 = [[190, 60], [199, 60], [199, 160], [190, 160]]


def _scaled(poly, k):
    return [[x * k, y * k] for x, y in poly]


def _item(src, floor, status, member, x, y, ppi, k=1.0, tag=None, run_pts=None):
    """An item whose positions and scale are multiplied by k: the same drawing at another scale."""
    run = src == "run"
    pts = [(px * k, py * k) for px, py in (run_pts or [])]
    geo = {"source": src, "element": "shear_wall", "whats": [] if run else ["riser"], "c": [x * k, y * k], "n": 1 if run else 2,
           "kinds": ["sanitary"], "run_pts": pts if run else [], "riser_pts": [] if run else [(x * k, y * k)], "labels": [], "sleeve_sizes": [],
           "tag": tag or "m", "sides": {"kind": None, "by": []}}
    mp = _scaled(member, k)
    geo["ppi"] = ppi * k
    geo["member_c"] = [sum(p[0] for p in mp) / len(mp), sum(p[1] for p in mp) / len(mp)]
    return {"_geo": geo, "status": status, "floor": floor, "track": "filed", "id": f"{src}-{floor}-{x}", "a_sheet_no": f"A-20{floor}",
            "frame": {"polygon_a": mp, "label": tag or "m"}, "crop": {"page_id": f"p{floor}", "member": mp}, "scale_pt_per_in": ppi * k,
            "spot": None, "evidence": {}, "approval": None}


class RunAndPlaceMembers(unittest.TestCase):
    """#4: a run joins a riser item only on the same member, and every merge distance is real inches, not points."""

    def test_a_run_across_another_wall_keeps_its_own_item(self):
        riser = _item("riser", "3", "flag", W1, 95.0, 100.0, 1.125, tag="W1")
        riser["_geo"]["riser_pts"] = [(95.0, 100.0), (95.0, 104.0)]
        run = _item("run", "3", "flag", W2, 195.0, 100.0, 1.125, tag="W2", run_pts=[(96.0, 100.0), (260.0, 100.0)])
        out = X.merge_places([riser, run], C.floors_words)
        self.assertEqual(len(out), 2)
        self.assertEqual(sorted(o["crop"]["member"][0][0] for o in out), [90, 190])

    def test_a_run_on_its_own_walls_riser_item_still_joins(self):
        riser = _item("riser", "3", "flag", W1, 95.0, 100.0, 1.125, tag="W1")
        run = _item("run", "3", "flag", W1, 95.0, 100.0, 1.125, tag="W1", run_pts=[(96.0, 100.0), (160.0, 100.0)])
        self.assertEqual(len(X.merge_places([riser, run], C.floors_words)), 1)

    def test_the_floor_to_floor_merge_is_the_same_decision_at_every_scale(self):
        # the same two floors 50 pt apart at 1.125 pt/in = 44 in: they merge at ANY scale that keeps the inches, and not when the inches grow
        for k in (0.25, 0.5, 1.0, 2.0, 4.0):
            a = _item("riser", "3", "flag", W1, 95.0, 100.0, 1.125, k=k)
            b = _item("riser", "4", "flag", W1, 95.0 + 50.0, 100.0, 1.125, k=k)
            self.assertEqual(len(X.merge_places([a, b], C.floors_words)), 1, k)
            far = _item("riser", "4", "flag", W1, 95.0 + 150.0, 100.0, 1.125, k=k)        # 133 in
            a2 = _item("riser", "3", "flag", W1, 95.0, 100.0, 1.125, k=k)
            self.assertEqual(len(X.merge_places([a2, far], C.floors_words)), 2, k)


class TypicalBelow(unittest.TestCase):
    """#6: a member drawn as stopping under a slab is below the LOWEST floor a typical plan names, and only there."""

    def test_below_members_go_to_the_lowest_named_floor_only(self):
        from lib import plan_structural as S
        for levels in (["FLOOR_5", "FLOOR_6", "FLOOR_7"], ["FLOOR_7", "FLOOR_5", "FLOOR_6"], ["FLOOR_2", "FLOOR_3"], ["FLOOR_4"]):
            lowest = min(levels, key=S._level_rank)
            below = {"attrs": {"drawn_as": "below"}}
            solid = {"attrs": {"drawn_as": "at_level"}}
            for typical in (True, False):
                got_below = [f for f in levels if S._floor_gets(below, f, levels, typical)]
                got_solid = [f for f in levels if S._floor_gets(solid, f, levels, typical)]
                self.assertEqual(got_solid, levels)
                self.assertEqual(got_below, [lowest] if typical else levels, (levels, typical))


class StructureDifferenceDirection(unittest.TestCase):
    """#7: a column the structural sheet draws and one the sleeve sheet draws are two lines, at every scale; the same one on two floors is one."""

    A = {"page_id": "A5", "sheet_number": "A-105", "sheet_title": "5TH FLOOR PLAN"}

    def _col(self, x0, redraw, level="FLOOR_5", k=1.0):
        at = {"material": "concrete", "drawn_as": "at_level"}
        if redraw:
            at["source"] = X.REDRAW_SOURCE
        a = dict(self.A, page_id="A" + str(level)[-1], sheet_number="A-10" + str(level)[-1])
        return {"track": "filed", "level": level, "element": "column", "tag": None, "a_sheet": a,
                "polygon_a": [[x0 * k, 0], [(x0 + 27) * k, 0], [(x0 + 27) * k, 27 * k], [x0 * k, 27 * k]], "attrs": at}

    def test_a_column_moved_between_the_sheets_is_two_lines_at_every_scale(self):
        for k in (0.5, 1.0, 3.0):
            rows = X.structure_differences([self._col(20, False, k=k), self._col(0, True, level="5", k=k)], {"A5": 1.125 * k}, {})
            self.assertEqual(len(rows), 2, k)
            self.assertEqual(len({r["flag_id"] for r in rows}), 2)
            notes = [l["note"] for l in X.merge_inconsistencies(rows, C.floors_words)]
            self.assertTrue(any("drawn on the structural sheet" in n for n in notes) and any("drawn on the sleeve sheet" in n for n in notes), notes)

    def test_the_same_column_on_two_floors_is_one_line(self):
        rows = X.structure_differences([self._col(20, False, "FLOOR_5"), self._col(20, False, "FLOOR_6"),
                                        self._col(0, True, "5"), self._col(0, True, "6")], {"A5": 1.125, "A6": 1.125}, {})
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(len(r["floors"]) == 2 for r in rows), [r["floors"] for r in rows])


def _pg(num, title, pid=None):
    return {"page_id": pid or num, "sheet_number": num, "sheet_title": title, "file_id": "F", "file_name": "F.pdf", "page_number": 1}


class SheetRoles(unittest.TestCase):
    """#8: which sheet is which comes from the number's discipline and the title, never from one set's numbering."""

    LAYOUTS = {
        "baily": {"plans": ["A-101.00", "A-102.00"], "notes": ["S-100.00", "S-401.00"], "details": ["S-402.00"]},
        "a2xx": {"plans": ["A-201", "A-202"], "notes": ["S-001", "S-002"], "details": ["S-301"]},
        "nohyphen": {"plans": ["A201", "A202"], "notes": ["S001", "S002"], "details": ["S301"]},
        "dotted": {"plans": ["A.201", "A.202"], "notes": ["S.001", "S.002"], "details": ["S.301"]},
    }

    def _pages(self, lay):
        a = [_pg(lay["plans"][0], "1ST FLOOR PLAN"), _pg(lay["plans"][1], "2ND FLOOR PLAN")]
        a += [_pg("A-501", "WALL SECTIONS"), _pg("A-301", "BUILDING ELEVATIONS"), _pg("A-601", "DOOR SCHEDULE")]
        s = [_pg(lay["notes"][0], "GENERAL NOTES"), _pg(lay["notes"][1], "LEGEND & ABBREVIATIONS"),
             _pg(lay["details"][0], "SHEAR WALL SECTIONS & TYPICAL DETAILS"), _pg("S-201", "1ST FLOOR FRAMING PLAN")]
        return a + s

    def test_architectural_floor_plans_are_found_in_every_numbering(self):
        from lib import plan_sleeves as SL
        for name, lay in self.LAYOUTS.items():
            got = SL.a_plans_by_floor(self._pages(lay))
            self.assertEqual(sorted(got), ["1", "2"], name)
            self.assertEqual([p["sheet_number"] for p in got["1"]], [lay["plans"][0]], name)

    def test_the_general_notes_and_the_wall_sections_are_found_in_every_numbering(self):
        for name, lay in self.LAYOUTS.items():
            pages = self._pages(lay)
            notes = [p["sheet_number"] for p in C.structural_note_pages(pages)]
            self.assertEqual(sorted(notes), sorted(lay["notes"]), name)
            secs = [p["sheet_number"] for p in C.wall_section_pages(pages)]
            self.assertIn(lay["details"][0], secs, name)
            self.assertNotIn("S-201", secs)
            self.assertNotIn(lay["plans"][0], notes + secs)


class UnknownFont(unittest.TestCase):
    """#8: a size printed in a font this reader has no table for is reported as not read, never guessed; the opening is still placed."""

    def test_an_unmapped_size_is_not_read_and_says_why(self):
        from lib import plan_sleeves as SL
        self.assertIsNone(SL.parse_opening_size("(cid:901)(cid:902)x(cid:903)"))
        self.assertIn("not read", SL.unread_reason("(cid:901)(cid:902)x(cid:903)"))
        self.assertIsNone(SL.unread_reason('12"x14"'))
        self.assertIsNone(SL.unread_reason(None))
        ok, how = SL._rect_confirmed(15.0, 13.0, None, 1.125, "(cid:901)x(cid:903)")
        self.assertFalse(ok)
        self.assertIn("not read", how)

    def test_a_known_size_is_read_whatever_the_surrounding_text(self):
        from lib import plan_sleeves as SL
        self.assertEqual(SL.parse_opening_size('12"x14"'), (12, 14))
        self.assertEqual(SL.parse_opening_size("12 x 14"), (12, 14))


class NonBaileyLayoutEndToEnd(unittest.TestCase):
    """The clash path gives the same answer for the same drawing under another numbering scheme and an unreadable font."""

    REG = {"usable": True, "margin": 4.0, "anchors": 5000, "best_peak_anchors": 900, "second_peak_anchors": 100,
           "corners_arch": 1000, "corners_other": 1000, "anchor_fraction": 0.9, "max_in": 1.0, "rms_in": 0.5,
           "wall_share_best": 0.5, "wall_share_second": 0.1}
    SCHEMES = {
        "A-1xx": ("A-103", "S-202", "P-103"),
        "A-2xx": ("A-203", "S-302", "P-203"),
        "no hyphen": ("A203", "S302", "P203"),
        "dotted": ("A.203", "S.302", "P.203"),
    }

    def _run(self, a_no, s_no, p_no):
        a = {"page_id": "a3", "sheet_number": a_no, "sheet_title": "THIRD FLOOR PLAN"}
        pages = [dict(a), {"page_id": "s3", "sheet_number": s_no, "sheet_title": "3RD FLOOR FRAMING PLAN"},
                 {"page_id": "p3", "sheet_number": p_no, "sheet_title": "THIRD FLOOR PLUMBING PLAN"}]
        wall = [[100, 0], [113.5, 0], [113.5, 200], [100, 200]]
        st = {"record_type": "structure", "track": "t", "element": "shear_wall", "tag": "SW1", "polygon_a": wall,
              "attrs": {"material": "concrete", "drawn_as": "at_level"}, "a_sheet": dict(a),
              "s_sheet": {"page_id": "s3", "sheet_number": s_no}, "registration": dict(self.REG)}
        riser = {"record_type": "stack", "track": "t", "tag_id": "SS-1", "plumbing_page_id": "p3", "plumbing_sheet": p_no, "a_sheet": dict(a),
                 "footprint_arch": {"type": "circle", "x": 106.0, "y": 100.0, "r": 3.0}, "pipe_systems": ["sanitary"], "registration": dict(self.REG)}
        # a duct opening whose printed size is set in a font nothing maps ("(cid:N)"): only its drawn box is evidence
        corners = [[91, 36], [145, 36], [145, 64], [91, 64]]
        op = {"record_type": "sleeve", "track": "t", "floor": "3", "kind": "opening", "system": "water", "printed_text": "(cid:901)x(cid:902)",
              "printed_size_in": None, "a_sheet": dict(a), "sheet": {"page_id": "sl3", "sheet_number": None}, "registration": dict(self.REG),
              "footprint_arch": {"type": "rect", "x": 118.0, "y": 50.0, "polygon": corners, "size_confirmed": False}}
        res = C.check_gated([st], [riser], pages, sleeves=[op], scales={"a3": 1.125})
        return res

    def test_the_same_drawing_gives_the_same_flags_under_every_numbering(self):
        got = {}
        for name, nos in self.SCHEMES.items():
            res = self._run(*nos)
            got[name] = (len(res["flags"]), sorted(f.get("kind") for f in res["flags"]), len(res["not_checked"]))
        self.assertEqual(len({str(v) for v in got.values()}), 1, got)
        self.assertGreaterEqual(next(iter(got.values()))[0], 1, got)

    def test_the_unread_opening_still_flags_where_its_box_crosses_the_wall(self):
        res = self._run(*self.SCHEMES["A-2xx"])
        kinds = [(e.get("what"), e.get("within_tolerance")) for f in res["flags"] for e in f.get("entries") or []]
        self.assertIn(("opening", False), kinds, kinds)
