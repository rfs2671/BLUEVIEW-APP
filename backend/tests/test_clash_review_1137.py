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
                # ruled (final review): a below-slab member goes to the lowest level of ANY multi-level pair, typical or not
                self.assertEqual(got_below, [lowest] if len(levels) > 1 else levels, (levels, typical))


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

    def test_a_column_moved_between_the_sheets_is_one_line_that_names_both_at_every_scale(self):
        for k in (0.5, 1.0, 3.0):
            rows = X.structure_differences([self._col(20, False, k=k), self._col(0, True, level="5", k=k)], {"A5": 1.125 * k}, {})
            self.assertEqual(len(rows), 1, k)
            self.assertAlmostEqual(rows[0]["off_in"], 20 / 1.125, delta=0.1)
            notes = [l["note"] for l in X.merge_inconsistencies(rows, C.floors_words)]
            self.assertTrue("structural sheet" in notes[0] and "sleeve sheet" in notes[0], notes)

    def test_the_same_column_on_two_floors_is_one_line(self):
        rows = X.structure_differences([self._col(20, False, "FLOOR_5"), self._col(20, False, "FLOOR_6"),
                                        self._col(0, True, "5"), self._col(0, True, "6")], {"A5": 1.125, "A6": 1.125}, {})
        self.assertEqual(len(rows), 1)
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
            self.assertEqual(sorted(notes), sorted(lay["notes"] + lay["details"]), name)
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
    """From sheet metadata to items with nothing injected between: the plan sheets come from the index by their numbers and titles
    (a_plans_by_floor, structural_notes_pages, the plumbing filter), the structural sheet from the REAL series pairing (pair_by_level),
    the pair gate from the clash code, and an opening whose printed size is set in a font nothing maps."""

    REG = {"usable": True, "margin": 4.0, "anchors": 5000, "best_peak_anchors": 900, "second_peak_anchors": 100,
           "corners_arch": 1000, "corners_other": 1000, "anchor_fraction": 0.9, "max_in": 1.0, "rms_in": 0.5,
           "wall_share_best": 0.5, "wall_share_second": 0.1, "wall_check": True}
    SCHEMES = {
        "A-1xx": ("A-10{n}", "S-20{n}", "P-20{n}", "S-001"),
        "A-2xx": ("A-20{n}", "S-30{n}", "P-30{n}", "S-001"),
        "no hyphen": ("A10{n}", "S20{n}", "P20{n}", "S001"),
        "dotted": ("A.10{n}", "S.20{n}", "P.20{n}", "S.001"),
        "A1.01": ("A1.0{n}", "S2.0{n}", "P2.0{n}", "S0.01"),
    }
    TITLES = {
        "plain": ("THIRD FLOOR PLAN", "3RD FLOOR FRAMING PLAN", "THIRD FLOOR PLUMBING PLAN"),
        "compound": ("THIRD FLOOR & SITE PLAN",
                      "3RD FLOOR FRAMING PLAN", "THIRD FLOOR PLUMBING & HVAC PLAN"),
    }

    def _index(self, nums, titles):
        a_no, s_no, p_no, notes_no = nums
        a_t, s_t, p_t = titles
        pages = []
        for n in (1, 2, 3):
            ordn = {1: "FIRST", 2: "SECOND", 3: "THIRD"}[n]
            sord = {1: "1ST", 2: "2ND", 3: "3RD"}[n]
            pages.append({"page_id": f"a{n}", "sheet_number": a_no.format(n=n), "sheet_title": a_t.replace("THIRD", ordn)})
            pages.append({"page_id": f"s{n}", "sheet_number": s_no.format(n=n), "sheet_title": s_t.replace("3RD", sord)})
            pages.append({"page_id": f"p{n}", "sheet_number": p_no.format(n=n), "sheet_title": p_t.replace("THIRD", ordn)})
        pages += [{"page_id": "n1", "sheet_number": notes_no, "sheet_title": "GENERAL NOTES"},
                  {"page_id": "n2", "sheet_number": notes_no[:-1] + "9", "sheet_title": "TYPICAL CONCRETE DETAILS"}]
        return pages

    def _run(self, nums, titles):
        from lib import plan_sleeves as SL
        from lib import plan_stacks as PS
        from lib import plan_structural as ST
        pages = self._index(nums, titles)
        a = SL.a_plans_by_floor(pages)["3"][0]
        pr = ST.pair_by_level(pages, series=ST.plan_series(pages, "S"), arch_series=ST.plan_series(pages, "A"))
        pair = next(x for x in pr["pairs"] if x["level"] == "FLOOR_3" or "3" in x["levels"])
        s = pair["s"]
        p = next(x for x in pages if PS._is_p(x) and "THIRD" in x["sheet_title"])
        a_ref = {k: a[k] for k in ("page_id", "sheet_number", "sheet_title")}
        s_ref = {k: s[k] for k in ("page_id", "sheet_number", "sheet_title")}
        wall = [[100, 0], [113.5, 0], [113.5, 200], [100, 200]]
        st = {"record_type": "structure", "track": "t", "element": "shear_wall", "tag": "SW1", "polygon_a": wall,
              "attrs": {"material": "concrete", "drawn_as": "at_level"}, "a_sheet": a_ref, "s_sheet": s_ref, "registration": dict(self.REG)}
        riser = {"record_type": "stack", "track": "t", "tag_id": "SS-1", "plumbing_page_id": p["page_id"], "plumbing_sheet": p["sheet_number"],
                 "a_sheet": a_ref, "footprint_arch": {"type": "circle", "x": 106.0, "y": 100.0, "r": 3.0}, "pipe_systems": ["sanitary"],
                 "registration": dict(self.REG)}
        corners = [[91, 36], [145, 36], [145, 64], [91, 64]]
        op = {"record_type": "sleeve", "track": "t", "floor": "3", "kind": "opening", "system": "water", "printed_text": "(cid:901)x(cid:902)",
              "printed_size_in": None, "a_sheet": a_ref, "sheet": {"page_id": "sl3", "sheet_number": None}, "registration": dict(self.REG),
              "footprint_arch": {"type": "rect", "x": 118.0, "y": 50.0, "polygon": corners, "size_confirmed": False}}
        return C.check_gated([st], [riser], pages, sleeves=[op], scales={a["page_id"]: 1.125}), pr, pages

    def test_the_same_drawing_gives_the_same_items_under_every_numbering_and_title_style(self):
        got = {}
        for (sn, nums), (tn, titles) in itertools.product(self.SCHEMES.items(), self.TITLES.items()):
            res, pr, _ = self._run(nums, titles)
            self.assertEqual(pr["refused"], [], (sn, tn, pr["refused"]))
            got[(sn, tn)] = (sorted(f.get("kind") for f in res["flags"]), len(res["not_checked"]))
        self.assertEqual(len({str(v) for v in got.values()}), 1, got)
        self.assertGreaterEqual(len(next(iter(got.values()))[0]), 1, got)

    def test_the_unread_opening_still_flags_where_its_drawn_box_crosses_the_wall(self):
        res, _pr, _ = self._run(self.SCHEMES["A-2xx"], self.TITLES["compound"])
        kinds = [(e.get("what"), e.get("within_tolerance")) for f in res["flags"] for e in f.get("entries") or []]
        self.assertIn(("opening", False), kinds, kinds)

    def test_the_notes_pages_are_found_in_every_numbering(self):
        for sn, nums in self.SCHEMES.items():
            notes = sorted(p["sheet_title"] for p in C.structural_note_pages(self._index(nums, self.TITLES["plain"])))
            self.assertEqual(notes, ["GENERAL NOTES", "TYPICAL CONCRETE DETAILS"], sn)


# ══════════════════════════════════════════════════════════════════════════
# Second independent review (9a7d7ada): one rule for every opening shape, compound titles, the real pairing, wording from the numbers
# ══════════════════════════════════════════════════════════════════════════

import itertools  # noqa: E402

WALL = [[100, 0], [113.5, 0], [113.5, 200], [100, 200]]        # 12 in thick at 1.125 pt/in
PPI = 1.125
RES = {"rule": "r", "residual_in": 2.67, "p_to_a_max_in": 1.0, "s_to_a_max_in": 1.0, "p_to_a_rms_in": None, "s_to_a_rms_in": None, "scale_note": None}


def _shape(kind, cx, half_pt, confirmed):
    if kind == "ring":
        return {"type": "circle", "x": cx, "y": 100.0, "r": half_pt, "size_confirmed": confirmed}
    if kind == "rect":
        return {"type": "rect", "x": cx, "y": 100.0, "size_confirmed": confirmed,
                "polygon": [[cx - half_pt, 100 - half_pt], [cx + half_pt, 100 - half_pt], [cx + half_pt, 100 + half_pt], [cx - half_pt, 100 + half_pt]]}
    # a polygon opening that is not an axis-aligned square: a diamond
    return {"type": "rect", "x": cx, "y": 100.0, "size_confirmed": confirmed,
            "polygon": [[cx - half_pt, 100], [cx, 100 - half_pt], [cx + half_pt, 100], [cx, 100 + half_pt]]}


class OneRuleForEveryShape(unittest.TestCase):
    """A sleeve or opening is the shape drawn on the sleeve sheet: a crossing is a flag whatever the shape and whatever happened to its size."""

    def test_a_drawn_crossing_is_a_flag_for_every_shape_and_every_way_the_size_went(self):
        # relation: centre offset from the wall face x=100, for a 6 in (3.375 pt) half-width: well inside, just inside, just outside (overlap), clear
        sizes = {"read": ('6"', [6, 6], True), "unread font": ("(cid:901)", None, False), "tagged to a schedule": (None, None, False)}
        for kind, (sz, (text, printed, conf)) in itertools.product(("ring", "rect", "diamond"), sizes.items()):
            for cx, expect in ((106.0, "flag"), (100.5, "flag"), (99.0, "flag"), (92.0, None)):
                thing = {"source": "sleeve", "kind": "round" if kind == "ring" else "opening", "printed_text": text, "printed_size_in": printed,
                         "footprint_arch": _shape(kind, cx, 3.375, conf)}
                e = X.vertical_entry(thing, WALL, PPI, RES)
                if expect is None:
                    self.assertTrue(e is None or e["gap_in"], (kind, sz, cx, e))
                    continue
                self.assertIsNotNone(e, (kind, sz, cx))
                twin = dict(thing, printed_text='6"', printed_size_in=[6, 6], footprint_arch=_shape(kind, cx, 3.375, True))
                same = X.vertical_entry(twin, WALL, PPI, RES)
                # the SAME drawing is judged the same whether its size was read, unreadable or tagged to a schedule
                self.assertEqual((e["within_tolerance"], e["relation"] if not conf else None, e["overlap_in"]),
                                 (same["within_tolerance"], e["relation"] if not conf else None, same["overlap_in"]), (kind, sz, cx))
                if cx in (106.0, 100.5):
                    self.assertFalse(e["within_tolerance"], (kind, sz, cx, e["tolerance_basis"]))

    def test_a_riser_is_still_placed_by_its_centre(self):
        thing = {"source": "riser", "footprint_arch": {"type": "circle", "x": 100.5, "y": 100.0, "r": 3.375, "size_confirmed": False}}
        e = X.vertical_entry(thing, WALL, PPI, RES)
        self.assertTrue(e["within_tolerance"])             # centre 0.44 in inside, under the residual: as before

    def test_a_label_and_a_box_that_disagree_are_a_finding_of_their_own(self):
        half = 12 * PPI
        cx = 100 - 6 * PPI
        thing = {"source": "sleeve", "kind": "opening", "printed_text": '8"x8"', "printed_size_in": [8, 8],
                 "footprint_arch": _shape("rect", cx, half, False)}
        e = X.vertical_entry(thing, WALL, PPI, RES)
        self.assertFalse(e["within_tolerance"])
        self.assertIn("disagree", e["size_disagreement"])
        self.assertIn('8"x8"', e["size_disagreement"])
        self.assertIn("24", e["size_disagreement"])
        agree = dict(thing, footprint_arch=_shape("rect", 100 - 3 * PPI, 4 * PPI, True))
        got = X.vertical_entry(agree, WALL, PPI, RES)
        self.assertIsNone(got["size_disagreement"])


# the title grammar: floor wording x extra qualifiers x separators x numbering styles
FLOORS = {"FIRST FLOOR": "1", "2ND FLOOR": "2", "THIRD FLOOR": "3", "ROOF": "roof", "CELLAR": "cellar"}
QUALS = ["", "SITE", "MECHANICAL BULKHEAD", "FOUNDATION", "PLUMBING", "HVAC", "FIRE SEPARATION", "LIFE SAFETY"]
SEPS = [" & ", " AND ", " / ", " - "]
NUMBERINGS = ["{L}-1{n:02d}", "{L}1{n:02d}", "{L}.1{n:02d}", "{L}1.{n:02d}", "{L}-1{n:02d}.00"]


class SheetRolesGrammar(unittest.TestCase):

    def _titles(self):
        for fl, q, sep in itertools.product(FLOORS, QUALS, SEPS):
            yield (f"{fl}{sep}{q} PLAN" if q else f"{fl} PLAN"), FLOORS[fl], q

    def test_a_discipline_comes_from_the_number_whatever_the_title_says(self):
        from lib import plan_sheet_kind as K
        for (title, _lv, _q), fmt, (letter, code) in itertools.product(self._titles(), NUMBERINGS, (("P", "P"), ("A", "A"), ("S", "S"), ("M", "M"))):
            page = {"sheet_number": fmt.format(L=letter, n=3), "sheet_title": title}
            self.assertEqual(K.discipline_of(page), code, page)

    def test_a_plan_of_a_floor_is_found_whatever_else_the_title_says(self):
        from lib import plan_sheet_kind as K
        for title, lv, q in self._titles():
            info = K.floor_plan_info({"sheet_number": "A-101", "sheet_title": title})
            # "<level> & FOUNDATION" is a form #1141 f4c0a27f deleted on purpose (FOUNDATION joined to another level: unparsed)
            if q == "LIFE SAFETY" or (q == "FOUNDATION" and " - " not in title) or (q == "MECHANICAL BULKHEAD" and lv.isdigit()) or (q == "MECHANICAL BULKHEAD" and lv in ("roof", "cellar") and " - " in title):                      # a word of the full not-a-plan list (plan_sheet_roles' own rule), or a numbered floor beside another level (no one set of floors), or a roof or a cellar joined to a bulkhead by a hyphen (a hyphen between two unnumbered levels can be read as a range, so the parser refuses it and says so: ruled intended)
                self.assertIsNone(info, title)
                continue
            self.assertIsNotNone(info, title)
            self.assertIn(lv, K.floor_keys(title), title)

    def test_stacks_pass_keeps_plumbing_sheets_titled_with_other_trades(self):
        from lib import plan_stacks as PS
        for t, fmt in itertools.product(("FIRST FLOOR PLUMBING & HVAC PLAN", "THIRD FLOOR STANDPIPE & PLUMBING PLAN", "ROOF PLUMBING & MECHANICAL PLAN"), NUMBERINGS):
            self.assertTrue(PS._is_p({"sheet_number": fmt.format(L="P", n=1), "sheet_title": t}), (t, fmt))
        self.assertFalse(PS._is_p({"sheet_number": "M-101", "sheet_title": "FIRST FLOOR PLUMBING & HVAC PLAN"}))

    def test_compound_titles_are_floor_plans_and_two_plans_of_a_floor_are_not_doubled(self):
        from lib import plan_sleeves as SL
        pages = [{"page_id": "1", "sheet_number": "A-101", "sheet_title": "FIRST FLOOR & SITE PLAN"},
                 {"page_id": "2", "sheet_number": "A-102", "sheet_title": "SECOND FLOOR PLAN"},
                 {"page_id": "3", "sheet_number": "A-103", "sheet_title": "ROOF & MECHANICAL BULKHEAD PLAN"},
                 {"page_id": "4", "sheet_number": "A-104", "sheet_title": "CELLAR PLAN"},
                 {"page_id": "5", "sheet_number": "A-002", "sheet_title": "SECOND FLOOR FIRE SEPARATION PLAN"}]
        got = {k: [p["sheet_number"] for p in v] for k, v in SL.a_plans_by_floor(pages).items()}
        self.assertEqual(got, {"1": ["A-101"], "2": ["A-102"], "roof": ["A-103"], "bulkhead": ["A-103"], "cellar": ["A-104"]})
        picks = SL.a_plan_picks(pages)
        self.assertEqual([(p["floor"], p["kept"], p["set_aside"]) for p in picks], [("2", ["A-102"], ["A-002"])])
        self.assertEqual(picks[0]["why"], "Compared with A-102, the plain 2nd floor plan; the fire separation plan A-002 was set aside.")

    def test_two_plain_plans_of_one_floor_are_both_kept(self):
        from lib import plan_sleeves as SL
        pages = [{"page_id": "1", "sheet_number": "A-101", "sheet_title": "FIRST FLOOR PLAN - EAST"},
                 {"page_id": "2", "sheet_number": "A-102", "sheet_title": "FIRST FLOOR PLAN - WEST"}]
        self.assertEqual(len(SL.a_plans_by_floor(pages)["1"]), 2)
        self.assertEqual(SL.a_plan_picks(pages), [])

    def test_the_real_set_indexes_read_as_before(self):
        import json
        import re
        from lib import plan_sheet_kind as K, plan_sheet_roles as R
        idx = __import__("pathlib").Path(os.environ.get("BAILY_INDEX", "C:/Users/asddd/bv-worktrees/ship/out/bailyrun/prod_index_baily.json"))
        if not idx.exists():
            self.skipTest("the Baily index file is not on this machine")
        pages = json.loads(idx.read_text(encoding="utf-8"))["document_page_index"]
        old = re.compile(r"^A-1\d\d(?:\.\d\d)?$")
        want = {}
        for p in pages:
            if old.match(str(p.get("sheet_number") or "").upper()):
                for fl in R.title_levels(p.get("sheet_title")):
                    want.setdefault(fl, []).append(p["sheet_number"])
        got = {k: [p["sheet_number"] for p in v] for k, v in K.floor_plans_by_floor(pages, "A")[0].items()}
        self.assertEqual(got, want)


class RealPairingFromSheetMetadata(unittest.TestCase):
    """No injected rows: the pairing runs from sheet numbers and titles, in four numbering styles, with compound titles."""

    STYLES = {"hyphen": ("S-20{}", "A-10{}"), "no hyphen": ("S20{}", "A10{}"), "dotted": ("S.20{}", "A.10{}"), "S2.01": ("S2.0{}", "A1.0{}")}

    def _pages(self, sf, af):
        out = []
        for i, (st, at) in enumerate([("1ST FLOOR FRAMING PLAN", "1ST FLOOR & SITE PLAN"), ("2ND FLOOR FRAMING PLAN", "2ND FLOOR PLAN"),
                                      ("3RD FLOOR FRAMING PLAN", "3RD FLOOR PLAN")]):
            out.append({"page_id": f"s{i}", "sheet_number": sf.format(i + 1), "sheet_title": st})
            out.append({"page_id": f"a{i}", "sheet_number": af.format(i + 1), "sheet_title": at})
        return out

    def test_every_numbering_style_pairs_the_same_three_floors(self):
        from lib import plan_structural as ST
        for name, (sf, af) in self.STYLES.items():
            pages = self._pages(sf, af)
            res = ST.pair_by_level(pages, series=ST.plan_series(pages, "S"), arch_series=ST.plan_series(pages, "A"))
            self.assertEqual(len(res["pairs"]), 3, (name, res["refused"]))
            self.assertEqual(res["refused"], [], name)

    def test_a_number_the_series_rule_cannot_read_is_refused_by_name(self):
        from lib import plan_structural as ST
        pages = self._pages("S-20{}", "A-10{}") + [{"page_id": "x", "sheet_number": "S-FRAMING-1", "sheet_title": "4TH FLOOR FRAMING PLAN"}]
        res = ST.pair_by_level(pages, series="2", arch_series="1")
        self.assertTrue(any("cannot be paired by series" in r["reason"] for r in res["refused"]), res["refused"])

    def test_the_clash_pair_gate_reads_the_same_numbers(self):
        for name, (sf, af) in self.STYLES.items():
            self.assertIsNotNone(C._PLAN_SHEET.match(af.format(1)), name)
            self.assertIsNotNone(C._PLAN_SHEET.match(sf.format(1)), name)


class NotesPages(unittest.TestCase):

    def test_the_approval_note_is_searched_on_every_notes_details_and_schedule_sheet(self):
        pages = [_pg("S-001", "GENERAL NOTES"), _pg("S-002", "TYPICAL CONCRETE DETAILS"), _pg("S-301", "SHEAR WALL SECTIONS"),
                 _pg("S-302", "COLUMN SCHEDULE"), _pg("S-303", "LEGEND & ABBREVIATIONS"), _pg("S-201", "1ST FLOOR FRAMING PLAN"),
                 _pg("A-101", "FIRST FLOOR PLAN"), _pg("S-999", "")]
        got = sorted(p["sheet_number"] for p in C.structural_note_pages(pages))
        self.assertEqual(got, ["S-001", "S-002", "S-301", "S-302", "S-303", "S-999"])


class SiteSentenceFromTheNumbers(unittest.TestCase):
    """The words of a 'check on site' item are built from the measured numbers: never 'less than an inch' beside 1.8 in."""

    def _m(self, ov=None, gap=None, depth=None, what="sleeve"):
        return {"_geo": {"measures": [{"what": what, "overlap_in": ov, "centre_depth_in": depth, "gap_in": gap}]}}

    def test_the_number_in_the_sentence_is_the_number_measured(self):
        import re
        for v in (0.05, 0.3, 0.97, 1.0, 1.29, 1.82, 2.34, 5.0, 12.4):
            t = X.site_sentence([self._m(ov=v)])
            self.assertEqual(float(re.search(r"by up to ([\d.]+) in", t).group(1)), round(v, 1), t)
            self.assertNotIn("less than an inch", t)
            t = X.site_sentence([self._m(gap=v, ov=None)])
            self.assertEqual(float(re.search(r"about ([\d.]+) in from", t).group(1)), round(v, 1), t)
            self.assertNotIn("touching", t.split(".")[0])
        m0 = self._m(ov=0.0, gap=0.0)
        m0["_geo"]["measures"][0]["line_in"] = 0.89
        self.assertIn("any gap between them is less than the thickness of a drawn line (0.9 in at this scale)", X.site_sentence([m0]))
        self.assertIn("2.3 in", X.site_sentence([self._m(depth=2.33, what="riser")]))

    def test_the_largest_of_several_numbers_is_the_one_said(self):
        t = X.site_sentence([self._m(ov=0.4), self._m(ov=1.82), self._m(ov=0.7)])
        self.assertIn("1.8 in", t)


class RunJoinedToAFlaggedRiser(unittest.TestCase):
    """Codex's finding: a run that starts at a flagged riser's circles is a line of that item, never a 'fine' item of its own."""

    def test_a_mild_run_at_a_flagged_riser_joins_it(self):
        riser = _item("riser", "1", "flag", W1, 95.0, 100.0, 1.125, tag="W1")
        riser["_geo"]["riser_pts"] = [(95.0, 100.0), (95.0, 104.0)]
        run = _item("run", "1", "within_tolerance", W1, 95.0, 100.0, 1.125, tag="W1", run_pts=[(96.0, 100.0), (110.0, 100.0)])
        run["_geo"]["measures"] = [{"what": "pipe run", "overlap_in": 1.29, "centre_depth_in": None, "gap_in": None}]
        out = X.merge_places([riser, run], C.floors_words)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["status"], "flag")
        line = next(d for d in out[0]["detail"] if d["label"] == "Pipe under the ceiling")
        self.assertIn("1.3 in", line["value"])

    def test_a_flagged_run_beside_a_milder_riser_leads_the_one_line_of_the_place(self):
        riser = _item("riser", "1", "within_tolerance", W1, 95.0, 100.0, 1.125, tag="W1")
        riser["_geo"]["riser_pts"] = [(95.0, 100.0)]
        run = _item("run", "1", "flag", W1, 95.0, 100.0, 1.125, tag="W1", run_pts=[(96.0, 100.0), (110.0, 100.0)])
        out = X.merge_places([riser, run], C.floors_words)
        self.assertEqual([i["status"] for i in out], ["flag"])

    def test_a_run_at_the_far_end_of_the_wall_does_not_join(self):
        riser = _item("riser", "1", "flag", W1, 95.0, 100.0, 1.125, tag="W1")
        riser["_geo"]["riser_pts"] = [(95.0, 100.0)]
        run = _item("run", "1", "within_tolerance", W1, 95.0, 100.0, 1.125, tag="W1", run_pts=[(96.0, 200.0), (110.0, 200.0)])
        self.assertEqual(len(X.merge_places([riser, run], C.floors_words)), 2)


class OpeningDrawnAsItIs(unittest.TestCase):
    def test_the_picture_outlines_an_opening_and_rings_a_circle(self):
        from lib import plan_clash_concrete as XX
        corners = [[91, 36], [145, 36], [145, 64], [91, 64]]
        it = {"frame": {"polygon_a": WALL}, "a_sheet": {"page_id": "a", "sheet_number": "A-103.00"}, "context": [],
              "entries": [{"x": 118.0, "y": 50.0, "r_pt": None, "polygon": corners, "what": "opening"},
                          {"x": 100.0, "y": 80.0, "r_pt": 3.0, "polygon": None, "what": "sleeve"}]}
        cr = XX.build_crop(it)
        self.assertEqual(cr["hits"], [corners])
        self.assertEqual(len(cr["marks"]), 1)
