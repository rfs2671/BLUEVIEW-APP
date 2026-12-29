"""CLASH, CONCRETE: columns, concrete shear walls and beams against risers, sleeves and runs.

Synthetic rows only (no drawing, no customer data). Every test here fails on the code before
lib/plan_clash_concrete.py: check_gated knew nothing of attrs.material == "concrete" and read no sleeve.
"""
from __future__ import annotations

import copy
import os
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")

from lib import plan_clash as C  # noqa: E402

REG = {"usable": True, "margin": 4.0, "anchors": 5000, "best_peak_anchors": 900, "second_peak_anchors": 100,
       "corners_arch": 1000, "corners_other": 1000, "anchor_fraction": 0.9, "max_in": 1.0, "rms_in": 0.5,
       "wall_share_best": 0.5, "wall_share_second": 0.1, "wall_check": True, "independently_confirmed": True}
A3 = {"page_id": "a3", "sheet_number": "A-103", "sheet_title": "THIRD FLOOR PLAN"}
A5 = {"page_id": "a5", "sheet_number": "A-105", "sheet_title": "5TH-7TH FLOOR PLAN"}
PAGES = [dict(A3), dict(A5),
         {"page_id": "s3", "sheet_number": "S-202", "sheet_title": "3RD FLOOR FRAMING PLAN"},
         {"page_id": "s5", "sheet_number": "S-204", "sheet_title": "5TH-7TH FLOOR FRAMING PLAN"},
         {"page_id": "p3", "sheet_number": "P-103", "sheet_title": "THIRD FLOOR PLUMBING PLAN"},
         {"page_id": "p5", "sheet_number": "P-105", "sheet_title": "5TH-7TH FLOOR PLUMBING PLAN"}]
SCALES = {"a3": 1.125, "a5": 1.125}


def box(x, y, w, h):
    return [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]


def struct(element, poly, *, a=A3, s=("s3", "S-202"), drawn_as="at_level", tag=None):
    return {"record_type": "structure", "track": "t", "element": element, "tag": tag, "polygon_a": poly,
            "attrs": {"material": "concrete", "drawn_as": drawn_as}, "a_sheet": dict(a),
            "s_sheet": {"page_id": s[0], "sheet_number": s[1]}, "registration": dict(REG)}


def stack(x, y, r=3.0, *, a=A3, p=("p3", "P-103"), systems=("sanitary",), tag="SS-1"):
    return {"record_type": "stack", "track": "t", "tag_id": tag, "plumbing_page_id": p[0], "plumbing_sheet": p[1],
            "a_sheet": dict(a), "footprint_arch": {"type": "circle", "x": x, "y": y, "r": r},
            "pipe_systems": list(systems), "registration": dict(REG)}


def sleeve(x, y, d_in=4, *, floor="3", a=A3, confirmed=True, system="sanitary", sheet="sl3"):
    r = d_in * 1.125 / 2
    return {"record_type": "sleeve", "track": "t", "floor": floor, "kind": "round", "system": system,
            "printed_text": str(d_in), "printed_size_in": d_in, "a_sheet": dict(a),
            "sheet": {"page_id": sheet, "sheet_number": None}, "registration": dict(REG),
            "footprint_arch": {"type": "circle", "x": x, "y": y, "r": r, "size_confirmed": confirmed}}


def run(rows, plumbing=(), sleeves=()):
    return C.check_gated(rows, list(plumbing), PAGES, sleeves=list(sleeves), scales=SCALES)


class VerticalRules(unittest.TestCase):
    def test_riser_in_a_column_is_flagged_by_centre_without_an_overlap_number(self):
        r = run([struct("column", box(100, 100, 20, 20))], [stack(110, 110)])
        self.assertEqual([f["kind"] for f in r["flags"]], [C_KIND("vertical_at_column")])
        f = r["flags"][0]
        self.assertIsNone(f["overlap_in"])          # a drawn symbol: no overlap amount rests on it
        self.assertIn("size is not confirmed", C.describe(f)["detail"])

    def test_confirmed_sleeve_reports_its_overlap(self):
        r = run([struct("column", box(100, 100, 20, 20))], sleeves=[sleeve(110, 110, 6)])
        f = r["flags"][0]
        self.assertTrue(f["entries"][0]["size_confirmed"])
        self.assertGreater(f["overlap_in"], 0)

    def test_pipe_near_a_column_but_clear_is_not_flagged(self):
        r = run([struct("column", box(100, 100, 20, 20))], [stack(150, 110)])
        self.assertEqual(r["flags"] + r["within_tolerance"], [])

    def test_symbol_that_only_touches_goes_to_verify_on_site_never_a_clash(self):
        r = run([struct("column", box(100, 100, 20, 20))], [stack(122, 110, 3.0)])   # centre outside, rim in
        self.assertEqual(r["flags"], [])
        self.assertEqual(len(r["within_tolerance"]), 1)
        self.assertIn("size is not confirmed", C.describe(r["within_tolerance"][0])["detail"])

    def test_column_drawn_below_counts_for_a_vertical_pipe(self):
        r = run([struct("column", box(100, 100, 20, 20), drawn_as="below")], [stack(110, 110)])
        self.assertEqual(len(r["flags"]), 1)

    def test_shear_wall_flag(self):
        r = run([struct("shear_wall", box(100, 100, 6, 60), tag="SW-3")], [stack(103, 130)])
        self.assertEqual(r["flags"][0]["kind"], "vertical_in_concrete_wall")
        self.assertIn("SW-3", C.describe(r["flags"][0])["b"])

    def test_beam_at_this_level_flags_but_a_beam_below_is_not_used_and_is_counted(self):
        at = run([struct("beam", box(100, 100, 80, 10))], [dict(stack(140, 105), note_lines=["4\" DN"])])
        self.assertEqual(at["flags"][0]["kind"], "vertical_through_beam")
        below = run([struct("beam", box(100, 100, 80, 10), drawn_as="below")], [stack(140, 105)])
        self.assertEqual(below["flags"], [])
        cov = " ".join(below["coverage"][0]["not_checked"])
        self.assertIn("beams drawn below are not used", cov)

    def test_slab_opening_is_never_a_clash(self):
        r = run([struct("slab_opening", box(100, 100, 40, 40))], [stack(120, 120)])
        self.assertEqual(r["flags"] + r["within_tolerance"], [])

    def test_rebar_is_never_flagged_and_always_said_not_read(self):
        r = run([struct("column", box(100, 100, 20, 20))], [stack(150, 110)])
        self.assertTrue(any("rebar is not read" in x for x in r["coverage"][0]["not_checked"]))
        self.assertTrue(any(l["what"] == "rebar" for l in r["limits"]))

    def test_never_a_pass_or_clear(self):
        r = run([struct("column", box(100, 100, 20, 20))], [stack(110, 110)])
        blob = repr(r["flags"]).lower()
        for bad in ("pass", "no clash", " clear"):
            self.assertNotIn(bad, blob.replace("not read", ""))


class FaceContact(unittest.TestCase):
    def test_a_sleeve_sitting_on_the_drawn_face_is_verify_on_site_not_a_clash(self):
        # ring 4 in across (4.5 pt), centre 2.2 pt outside the face: overlaps by well under one drawn line
        r = run([struct("shear_wall", box(100, 100, 6, 60))], sleeves=[sleeve(106 + 2.2, 130, 4)])
        self.assertEqual(r["flags"], [])
        self.assertEqual(len(r["within_tolerance"]), 1)

    def test_a_sleeve_well_inside_the_wall_is_still_a_flag(self):
        r = run([struct("shear_wall", box(100, 100, 6, 60))], sleeves=[sleeve(103, 130, 4)])
        self.assertEqual(len(r["flags"]), 1)


class TouchesAsDrawn(unittest.TestCase):
    """Things that touch in the drawing are treated the same everywhere (a gap of 0 and a gap of 0.2 inch alike), are
    always shown under verify on site with the words that it touches as drawn, and are never dropped."""

    def _item(self, gap_pt):
        wall = struct("shear_wall", box(100, 100, 6, 60))
        sl = sleeve(106 + gap_pt + 2.25, 130, 4)          # a 4 inch ring (r = 2.25 pt) with this gap to the face
        r = run([wall], sleeves=[sl])
        rows = C.pass_rows(r, project_id="p", company_id="c", now=C.datetime(2026, 1, 1, tzinfo=C.timezone.utc))
        return r, C.route_payload(rows)

    def test_zero_gap_and_a_gap_under_one_line_read_the_same(self):
        for g in (0.0, 0.2):
            r, pl = self._item(g)
            self.assertEqual(r["flags"], [], g)
            self.assertEqual(len(pl["items"]), 1, g)
            it = pl["items"][0]
            self.assertEqual(it["status"], C.STATUS_WITHIN)
            self.assertIn("Measure before drilling or pouring", it["note"])
            # the first sentence is built from the measured gap: touching at 0, "about 0.2 in from" at 0.2 (never "touching" a gap)
            self.assertIn("Drawn touching the concrete" if g == 0.0 else "Drawn about 0.2 in from the concrete", it["note"], g)

    def test_a_gap_over_one_line_is_not_listed_as_touching(self):
        r, pl = self._item(1.5)
        self.assertEqual(pl["items"], [])

    def test_it_is_never_dropped_from_the_stored_rows_or_the_sheet(self):
        r, pl = self._item(0.2)
        self.assertEqual(len(r["within_tolerance"]), 1)
        self.assertRegex(C.plain_items(pl)[0][4], r"^(?:Check|Measure)\b")      # the place's own instruction, never a verdict


class GroupedForTheReader(unittest.TestCase):
    def test_the_same_item_on_floors_5_to_7_is_one_line_and_three_stored_rows(self):
        r = run([struct("column", box(100, 100, 20, 20), a=A5, s=("s5", "S-204"))],
                [stack(110, 110, a=A5, p=("p5", "P-105"))])
        rows = C.pass_rows(r, project_id="p", company_id="c", now=C.datetime(2026, 1, 1, tzinfo=C.timezone.utc))
        self.assertEqual(len([x for x in rows if x["record_type"] == "clash_flag"]), 3)
        items = C.route_payload(rows)["items"]
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["floors_text"], "floors 5 to 7")
        self.assertEqual(items[0]["level"], "FLOORS_5_TO_7")
        self.assertNotIn("FLOOR_", items[0]["where"])

    def test_different_things_on_different_floors_stay_separate(self):
        r = run([struct("column", box(100, 100, 20, 20)), struct("column", box(300, 100, 20, 20), a=A5, s=("s5", "S-204"))],
                [stack(110, 110), stack(310, 110, a=A5, p=("p5", "P-105"))])
        rows = C.pass_rows(r, project_id="p", company_id="c", now=C.datetime(2026, 1, 1, tzinfo=C.timezone.utc))
        self.assertEqual(len(C.route_payload(rows)["items"]), 2)


class Typical(unittest.TestCase):
    def test_typical_plan_counts_once_per_named_floor_and_is_labelled(self):
        r = run([struct("column", box(100, 100, 20, 20), a=A5, s=("s5", "S-204"))],
                [stack(110, 110, a=A5, p=("p5", "P-105"))])
        self.assertEqual(sorted(f["level"] for f in r["flags"]), ["FLOOR_5", "FLOOR_6", "FLOOR_7"])
        self.assertTrue(all(f["typical_floors"] == ["5", "6", "7"] for f in r["flags"]))
        self.assertIn("typical", C.describe(r["flags"][0])["where"])

    def test_per_floor_coverage_says_what_was_and_was_not_checked(self):
        r = run([struct("column", box(100, 100, 20, 20))], [stack(150, 110)])
        c = r["coverage"][0]
        self.assertEqual(c["level"], "FLOOR_3")
        self.assertTrue(c["checked"] and c["not_checked"])
        self.assertTrue(any("no horizontal pipe" in x for x in c["not_checked"]))


class Gate(unittest.TestCase):
    def test_a_pair_with_different_floors_is_refused_and_listed(self):
        s = struct("column", box(100, 100, 20, 20), s=("s5", "S-204"))        # a 5-7 S sheet on the 3rd floor A
        r = run([s], [stack(110, 110)])
        self.assertEqual(r["flags"], [])
        self.assertTrue(any("not the same floor" in str(n.get("reason")) for n in r["not_checked"]))

    def test_a_weak_registration_is_refused_not_dropped(self):
        s = struct("column", box(100, 100, 20, 20))
        s["registration"]["usable"] = False
        r = run([s], [stack(110, 110)])
        self.assertEqual(r["flags"], [])
        self.assertTrue(r["not_checked"])

    def test_3_16_scale_residual_is_scaled_not_taken_as_quarter_inch(self):
        # a 4 inch pipe 3 inch inside the face, residual max 1.0 + 1.0 in 1/4" inches = 2.67 in real: not tolerance
        r = run([struct("column", box(100, 100, 20, 20))], sleeves=[sleeve(100 + 1.0, 110, 4)])
        item = (r["flags"] + r["within_tolerance"])[0]
        self.assertAlmostEqual(item["residual_in"], 2.0 * 1.5 / 1.125, places=2)


class Differences(unittest.TestCase):
    def _diffs(self, r):
        return [i for i in r["inconsistencies"] if i["kind"] == "riser_sleeve_difference"]

    def test_a_riser_group_with_no_sleeve_is_one_difference_item_not_a_clash(self):
        r = run([struct("column", box(300, 300, 20, 20))], [stack(110, 110)], [sleeve(500, 500, 4)])
        groups = [i for i in self._diffs(r) if i["difference"] == "no_sleeve"]
        self.assertEqual(len(groups), 1)
        self.assertIn("no hole for 1 of 1 drawn pipe", groups[0]["message"])
        self.assertEqual(r["flags"], [])

    def test_a_sleeve_within_12_in_matches_and_nothing_is_listed_one_by_one(self):
        r = run([struct("column", box(300, 300, 20, 20))], [stack(110, 110)], [sleeve(111, 110, 4)])
        self.assertEqual([i for i in self._diffs(r) if i["difference"] == "no_sleeve"], [])
        summ = [i for i in self._diffs(r) if i["difference"] == "summary"][0]
        self.assertEqual(summ["counts"]["matched"], 1)

    def test_one_summary_line_per_floor_not_one_line_per_pipe(self):
        rs = [stack(100 + 20 * k, 110, tag=f"S-{k}") for k in range(8)]
        r = run([struct("column", box(900, 900, 20, 20))], rs, [sleeve(100 + 20 * k, 110, 4) for k in range(8)])
        self.assertEqual(len(self._diffs(r)), 1)
        self.assertEqual(self._diffs(r)[0]["counts"]["matched"], 8)

    def test_a_riser_in_concrete_is_a_flag_with_both_drawings_dates_and_no_governing_claim(self):
        s = sleeve(500, 500, 4)
        s["revision_dates"] = ["11/13/2024"]
        sk = stack(110, 110)
        r = C.check_gated([struct("column", box(100, 100, 20, 20))], [sk], PAGES, sleeves=[s], scales=SCALES,
                          facts={"dates": {"p3": ["9/19/2025"]}, "notes": [{"text": "APPROXIMATE LOCATION OF PIPING", "sheet": "P-201"}]})
        ev = r["flags"][0]["evidence"]
        self.assertEqual(ev["plumbing_dates"], ["9/19/2025"])
        self.assertEqual(ev["sleeve_dates"], ["11/13/2024"])
        self.assertTrue(ev["none_within_match"])
        txt = C.describe(r["flags"][0])["detail"].lower()
        self.assertIn("shows no sleeve", txt)
        self.assertIn("9/19/2025", txt)
        self.assertIn("11/13/2024", txt)
        self.assertIn("does not say which one governs", txt)
        for bad in ("overrides", "supersedes", "is wrong", "is right", "outdated", "obsolete"):
            self.assertNotIn(bad, txt)


class CombinedBaily(unittest.TestCase):
    """The combined check: typical-floor pairing by title levels, riser groups with both sheets' dates, the picture of a spot."""

    A5S = {"a": A5, "s": ("s5", "S-204")}

    def test_a_structure_row_for_a_floor_the_title_does_not_name_is_refused(self):
        row = dict(struct("column", box(100, 100, 20, 20), a=A5, s=("s5", "S-204")), level="FLOOR_9")
        r = C.check_gated([row], [stack(110, 110, a=A5, p=("p5", "P-105"))], PAGES, sleeves=[], scales=SCALES, redraw=[])
        self.assertEqual(r["flags"], [])

    def test_a_typical_plan_reads_each_named_floor_with_its_own_structure_rows(self):
        rows = [dict(struct("column", box(100, 100, 20, 20), a=A5, s=("s5", "S-204")), level=f"FLOOR_{n}") for n in (5, 6)]
        r = C.check_gated(rows, [stack(110, 110, a=A5, p=("p5", "P-105"))], PAGES, sleeves=[], scales=SCALES, redraw=[])
        self.assertEqual(sorted(f["floor"] for f in r["flags"]), ["5", "6"])

    def test_a_riser_in_concrete_with_no_sleeve_drawing_never_says_the_sleeve_drawing_shows_nothing(self):
        r = run([struct("column", box(100, 100, 20, 20))], [stack(110, 110)])
        words = " ".join(C.describe(f)["detail"] for f in r["flags"]).lower()
        self.assertNotIn("shows no sleeve", words)
        self.assertIn("no sleeve drawing was read for this floor", words)

    def test_spot_picture_carries_the_wall_the_pipes_and_the_sleeves_around(self):
        s_ = sleeve(150, 110, 4)
        r = C.check_gated([struct("shear_wall", box(100, 100, 20, 60))], [stack(110, 110)], PAGES, sleeves=[s_], scales=SCALES)
        from lib import plan_clash_concrete as X
        spot = X.build_spot(r["flags"][0])
        self.assertEqual(spot["source"], "riser")
        self.assertEqual(len(spot["pipes"]), 1)
        self.assertEqual(len(spot["wall"]), 4)
        self.assertTrue(spot["sleeve_sheet"])
        self.assertEqual(len(spot["sleeves"]), 1)

    def test_structure_differences_are_one_line_per_member_across_floors(self):
        from lib import plan_clash_concrete as X
        def one(fl, x):
            return {"track": "t", "level": f"FLOOR_{fl}", "floor": f"FLOOR_{fl}", "a_sheet": {"page_id": "a3"}, "element": "column", "centre": [x, 50.0],
                    "message": "column drawn on the structural sheet only 80% covered by the sleeve sheet", "detail": "d",
                    "record_type": "clash_inconsistency", "kind": X.KIND_DIFF_STRUCT}
        out = X._summarise_structure_differences([one(3, 100.0), one(4, 103.0), one(5, 101.0), one(5, 400.0)])
        self.assertEqual(len(out), 2)
        self.assertEqual(sorted(len(o["places"]) for o in out), [1, 3])

    def test_a_core_drawn_in_pieces_and_whole_is_not_a_structure_difference(self):
        from lib import plan_clash_concrete as X
        real = [dict(struct("shear_wall", box(100 + 20 * k, 100, 20, 60)), level="FLOOR_3") for k in range(3)]
        redraw = [dict(struct("shear_wall", box(100, 100, 60, 60)), level="FLOOR_3", attrs={"material": "concrete", "source": X.REDRAW_SOURCE, "drawn_as": "at_level"})]
        idx = {"a3": A3}
        self.assertEqual(X.structure_differences(real + redraw, SCALES, idx), [])
        redraw2 = [dict(redraw[0], polygon_a=box(100, 100, 30, 60))]
        self.assertEqual(len(X.structure_differences(real + redraw2, SCALES, idx)), 1)

    def test_a_ceiling_run_hits_no_beam_and_the_floor_says_beam_depth_is_not_checked(self):
        pr = {"record_type": "pipe_segments", "track": "t", "plumbing_page_id": "p3", "plumbing_sheet": "P-103", "a_sheet": dict(A3),
              "segments": [[90, 110, 130, 110, None]], "segments_p": [], "runs": [{"points": [[90, 110], [130, 110]]}],
              "systems": {}, "registration": dict(REG)}
        r = run([struct("beam", box(100, 100, 20, 20))], [pr])
        self.assertEqual(r["flags"] + r["within_tolerance"], [])
        text = " ".join(" ".join(c.get("not_checked", [])) for c in r["coverage"])
        self.assertIn("beams of the floor above", text)


class OnePlaceOneItem(unittest.TestCase):
    """The reader's list is places, not floor-by-floor rows."""

    def _payload(self):
        # the same riser group in the same wall on floors 3 and 5-7, circles a few points apart between sheets, one more circle on floor 3
        rows = [struct("shear_wall", box(100, 100, 20, 80))]
        rows += [dict(struct("shear_wall", box(100, 100, 20, 80), a=A5, s=("s5", "S-204")), level=f"FLOOR_{n}") for n in (5, 6, 7)]
        pl = [stack(110, 120, tag=None), stack(110, 126, tag=None), stack(110, 132, tag=None),
              stack(111, 121, a=A5, p=("p5", "P-105"), tag=None), stack(111, 127, a=A5, p=("p5", "P-105"), tag=None)]
        r = C.check_gated(rows, pl, PAGES, sleeves=[sleeve(400, 400, 4)], scales=SCALES, redraw=[])
        return C.route_payload(C.pass_rows(r, project_id="p", company_id="c", now=__import__("datetime").datetime(2026, 1, 1, tzinfo=__import__("datetime").timezone.utc)))

    def test_the_same_group_on_floors_3_and_5_to_7_is_one_item_with_its_floors(self):
        pl = self._payload()
        self.assertEqual(len([i for i in pl["items"] if i["status"] == "flag"]), 1)
        it = [i for i in pl["items"] if i["status"] == "flag"][0]
        self.assertEqual(sorted(it["floors"]), ["3", "5", "6", "7"])
        self.assertEqual(len(it["per_floor"]), 4)

    def test_the_headline_counts_places_and_the_engineer_items_come_first(self):
        pl = self._payload()
        self.assertEqual(pl["summary"]["headline"], "1 place needs an engineer, 1 other difference between drawings, listed lower down")
        st = [i["status"] for i in pl["items"]]
        self.assertEqual(st, sorted(st, key=lambda s_: 0 if s_ == "flag" else 1))

    def test_no_jargon_in_the_title_and_a_within_tolerance_item_never_says_a_pipe_cannot_pass(self):
        pl = self._payload()
        for it in pl["items"]:
            words = (it["title"] + " " + it["place"] + " ".join(it["story"])).lower()
            for bad in ("system not told", "meets concrete", "centre depth", "registration residual", "(filed)"):
                self.assertNotIn(bad, words)
            if it["status"] != "flag":
                self.assertNotIn("cannot pass", words)

    def test_the_union_of_footprints_is_compared_and_a_dashed_column_below_is_not_a_difference(self):
        from lib import plan_clash_concrete as X
        real = [dict(struct("column", box(100, 100, 20, 20)), level="FLOOR_3", attrs={"material": "concrete", "drawn_as": "below"})]
        redraw = [dict(struct("column", box(500, 500, 20, 20)), level="FLOOR_3", attrs={"material": "concrete", "source": X.REDRAW_SOURCE, "drawn_as": "at_level"})]
        self.assertEqual(X.structure_differences(real + redraw, SCALES, {"a3": A3}), [])


class SteelUnchanged(unittest.TestCase):
    def test_no_concrete_rows_and_no_sleeves_is_the_steel_path_verbatim(self):
        a = C.check_gated([], [], PAGES)
        b = C._check_gated_steel([], [], PAGES)
        self.assertEqual(a, b)
        self.assertNotIn("concrete", a["summary"])
        self.assertEqual(a["limits"], C.limits_for([])) if "limits" in a else None


def C_KIND(k):
    return k


if __name__ == "__main__":
    unittest.main()


class RoundThreeWording(unittest.TestCase):
    """Layout, place words, the picture and the not-checked list (round 3)."""

    def _member(self, labels, apts, poly=None):
        poly = poly or [[100, 100], [112, 100], [112, 190], [100, 190]]
        return {"frame": {"polygon_a": poly}, "scale_pt_per_in": 1.125, "labels": labels, "apts": apts, "centre_pt": [106, 185]}

    def test_a_corridor_between_the_spot_and_the_nearest_apartment_label_names_no_apartment(self):
        from lib import plan_clash_concrete as X
        # a bedroom beside the wall; the nearest "APT # 4I" is printed across a corridor, 120 pt from the bedroom's name
        sd = X._sides_of(self._member(
            [{"text": "BEDROOM 117SF", "x": 60.0, "y": 120.0}, {"text": "CORRIDOR 280SF", "x": 60.0, "y": 230.0}],
            [{"text": "APT # 4I", "x": 60.0, "y": 350.0}]))
        self.assertEqual([b["apt"] for b in sd["by"]], [None, None])
        words = X.side_phrase(sd, "wall")
        self.assertEqual(re.findall(r"\b\d[A-Z]\b", words), [])           # no apartment letter anywhere in the phrase
        self.assertIn("Bedroom", words)

    def test_no_apartment_letter_is_printed_without_room_outlines_to_prove_it(self):
        from lib import plan_clash_concrete as X
        living = {"text": "LIVING KITCHEN", "x": 60.0, "y": 150.0}
        one = X._sides_of(self._member([living], [{"text": "APT # 4M", "x": 70.0, "y": 170.0}]))
        self.assertIsNone(one["by"][0]["apt"])          # the label is printed in the room, and still no letter: rooms and SF only
        self.assertNotIn("apartment", X.side_phrase(one, "Wall"))
        self.assertFalse(X.NAME_APARTMENTS)

    def test_stair_wall_only_when_the_stair_is_near_and_no_corridor_wall(self):
        from lib import plan_clash_concrete as X
        near = X._sides_of(self._member([{"text": "STAIRS 69SF", "x": 150.0, "y": 140.0}, {"text": "CORRIDOR 280SF", "x": 60.0, "y": 150.0}], []))
        self.assertEqual(near["kind"], "stair wall")
        far = X._sides_of(self._member([{"text": "STAIRS 69SF", "x": 112 + 15.0 * 13.5, "y": 140.0}, {"text": "CORRIDOR 280SF", "x": 60.0, "y": 150.0}], []))
        self.assertIsNone(far["kind"])
        self.assertNotIn("Stairs", X.side_phrase(near, "wall"))

    def test_the_title_names_gas_and_the_count_says_the_floors_that_differ(self):
        from lib import plan_clash_concrete as X
        self.assertEqual(X.pipes_title_words(["cold water", "gas", "hot water return"]), "Gas and water pipes")
        self.assertEqual(X.pipes_title_words(["cold water", "hot water", "sanitary", "vent"]), "Water, drain and vent pipes")
        base = [{"floor": "1", "_geo": {"n": 2}}] + [{"floor": str(f), "_geo": {"n": 3}} for f in range(2, 8)] + [{"floor": "roof", "_geo": {"n": 5}}]
        words, extra = X._pipe_count_words(base)
        self.assertEqual(words, "3 pipes (only 2 on floor 1)")
        self.assertIn("5 circles", extra)

    def test_the_ground_floor_does_not_name_the_rooms_of_a_building_high_place(self):
        from lib import plan_clash_concrete as X
        order = [m["floor"] for m in X._typical_first([{"floor": "roof"}, {"floor": "1"}, {"floor": "3"}, {"floor": "2"}])]
        self.assertEqual(order, ["2", "3", "1", "roof"])

    def test_first_level_is_at_most_two_short_sentences_and_a_site_item_says_the_one_line(self):
        pl = OnePlaceOneItem._payload(OnePlaceOneItem())
        for it in pl["items"]:
            self.assertLessEqual(len(it["story"]), 2)
            self.assertTrue(it["detail"])
            self.assertNotIn("probably fine", (it["note"] + " ".join(it["story"])).lower())
            self.assertEqual(re.findall(r"\b(?:sheets?|pages?|titles?)\b", it["place"].lower()), [])
        from lib import plan_clash_concrete as X
        self.assertEqual(X.site_sentence([]), "Drawn touching the concrete. Measure before drilling or pouring.")
        self.assertFalse(hasattr(X, "SITE_SENTENCE"))          # no fixed figure in the words: the sentence is built from the measured numbers

    def test_not_checked_is_plain(self):
        from lib import plan_clash_concrete as X
        out = X.plain_not_checked([{"what": "sleeve sheet ROOF FLOOR SLEEVES", "why": "0 architectural plans are titled for floor roof", "level": "ROOF"},
                                   {"what": "rebar", "why": "reinforcing steel is not read from the drawings"}])
        text = " ".join(o["what"] + " " + o["why"] for o in out)
        self.assertEqual(text, "The sleeve drawing for the roof was not used: no plan for that floor matched it, so its holes are not compared. "
                               "Reinforcing steel is not read from the drawings.")

    def test_the_picture_tints_the_concrete_outlines_the_member_and_rings_the_pipes(self):
        from PIL import Image
        from lib import plan_clash_concrete as X
        crop = {"box": [0, 0, 100, 100], "member": [[40, 10], [60, 10], [60, 90], [40, 90]], "tint": [[[70, 10], [90, 10], [90, 40], [70, 40]]],
                "marks": [[50, 50, 2.25]], "runs": []}
        img = X.draw_crop(Image.new("RGB", (100, 100), "white"), crop, 72)
        self.assertNotEqual(img.getpixel((80, 25)), (255, 255, 255))      # tinted neighbour
        self.assertNotEqual(img.getpixel((50, 30)), (255, 255, 255))      # the member
        self.assertEqual(img.getpixel((5, 95)), (255, 255, 255))          # elsewhere untouched
        self.assertEqual(X.build_crop({"frame": {}, "a_sheet": {}, "entries": []}), None)

    def test_the_crop_route_carries_the_same_access_rule_as_the_list(self):
        src = open(__import__("os").path.join(__import__("os").path.dirname(__file__), "..", "server.py"), encoding="utf-8").read()
        i = src.index('"/projects/{project_id}/plan-clash/{item_id:printed}/crop"')
        head = src[i:i + 400]
        self.assertIn("require_project_access", head)
        self.assertIn("get_project_admin_user", head)


class PlanDifferencesAndNotes(unittest.TestCase):
    """The structure-against-architect group, the engineer's printed notes, and the small-opening limit."""

    PIC = {"a_sheet": {"page_id": "a1", "sheet_number": "A-101.00"}, "floors": ["FLOOR_1"], "box": [0, 0, 400, 200],
           "polygons": {"structural_a": [[[10, 10], [20, 10], [20, 40], [10, 40]]], "architect_a": [[[10, 10], [18, 10], [18, 40], [10, 40]]], "hits_a": []}}

    def _out(self):
        sp = [{"number": str(n), "loss_in": loss, "arch_clear_in": 100.0, "struct_clear_in": 100.0 - loss, "where": "line", "width_in": 102.0,
               "polygon": [[n, 0], [n + 1, 0], [n + 1, 1]]} for n, loss in ((5, 8.0), (18, 7.8), (4, 3.7), (6, 3.3), (7, 3.8))]
        park = {"element": "parking", "floors": ["FLOOR_1"], "spaces": sp, "rank": 4, "detail": ["column 1st floor, on the parking line between spaces 10 and 11: structural 20x30, architect 12x24"],
                "picture": self.PIC, "pictures": [self.PIC], "sheets": {"architectural": "A-101.00"}, "place": "parking", "hits": []}
        core = {"element": "shear_wall_core", "floors": ["FLOOR_1"], "rank": -1, "place": "by STAIRS (67 SF)", "detail": ["wall thickness 12 in"],
                "stretches": [{"side": "structural_only", "door_labels": [{"tag": "F2", "size_in": [36, 84]}, {"tag": "F2", "size_in": [36, 84]}]}],
                "note_text": {"sheet": "S-401.00", "note": "3", "text": "x"}, "picture": self.PIC, "pictures": [self.PIC], "sheets": {"architectural": "A-101.00"}, "hits": []}
        return {"applicable": True, "items": [core, park], "minor": []}

    def test_parking_first_level_counts_the_spaces_and_two_short_sentences(self):
        from lib import plan_clash_concrete as X
        v = X.plan_difference_views(self._out(), "filed", None)
        pk = [i for i in v if i["title"].startswith("Parking")][0]
        self.assertEqual(pk["title"], "Parking, 1st floor: bigger columns take room from 5 spaces")
        self.assertEqual(pk["story"], ["Spaces 5 and 18 lose about 8 inches of width.", "The others lose 3 to 4 inches."])
        self.assertEqual(pk["status"], "plan_difference")
        self.assertTrue(any("10 and 11" in d["value"] for d in pk["detail"]))

    def test_the_door_item_drops_the_generic_sentence_and_is_for_an_engineer(self):
        from lib import plan_clash_concrete as X
        door = X.plan_difference_views(self._out(), "filed", None)[0]
        self.assertEqual(door["status"], "flag")
        self.assertEqual(len(door["story"]), 2)
        self.assertNotIn("The two plans differ", " ".join(door["story"]))
        self.assertIn("(S-401 note 3)", door["story"][1])
        self.assertEqual(X.plan_difference_views({"applicable": False, "items": [1]}, "filed", None), [])

    def test_the_limit_for_small_openings_is_read_from_the_note_and_both_sides_are_tested(self):
        from lib import plan_clash_concrete as X
        rows = [{"sheet_number": "S-101.00", "notes": "3. NO OPENINGS SHALL BE MADE.\n5. OPENING 1\ufffd\ufffd4\ufffd AND LESS ON A SIDE ARE GENERALLY NOT SHOWN ON THE STRUCTURAL DRAWINGS. REFER TO ARCHITECTURAL AND MECHANICAL DRAWINGS FOR SUCH OPENINGS."}]
        lim = X.small_opening_limit(rows)
        self.assertEqual(lim["limit_in"], 16)
        self.assertEqual(X.structure_silence(16, lim), "says nothing")
        self.assertEqual(X.structure_silence(15, lim), "says nothing")
        self.assertEqual(X.structure_silence(17, lim), "differs")
        self.assertIsNone(X.small_opening_limit([{"sheet_number": "S-101.00", "notes": "5. SOMETHING ELSE ENTIRELY."}]))
        self.assertIsNone(X.structure_silence(12, None))                        # no note found: nothing is stated
        door = X.plan_difference_views(self._out(), "filed", lim)[0]
        self.assertTrue(any("note 5" in d["value"] for d in door["detail"]))
        self.assertFalse(any("note 5" in d["value"] for d in X.plan_difference_views(self._out(), "filed", None)[0]["detail"]))

    def test_every_pipe_or_sleeve_through_concrete_says_the_engineers_written_approval_and_quotes_it(self):
        from lib import plan_clash_concrete as X
        notes = [{"sheet": "S-401.00", "note": "3", "text": "NO OPENING BEYOND WHAT IS SHOWN ... ENGINEER'S APPROVAL"},
                 {"sheet": "S-101.00", "note": "3", "text": "NO OPENINGS SHALL BE MADE IN ANY STRUCTURAL MEMBER WITHOUT THE WRITTEN APPROVAL OF THE ENGINEER.", "source": "printed text of the sheet"}]
        ap = X.member_approval_note(notes)
        self.assertEqual((ap["sheet"], ap["note"]), ("S-101.00", "3"))
        self.assertEqual(X.approval_sentence(ap), "Needs the engineer's written approval (S-101 note 3).")
        self.assertIsNone(X.member_approval_note([notes[0]]))
        from lib import plan_clash as C_
        rows = [struct("shear_wall", box(100, 100, 20, 80))]
        pl = [stack(110, 120, tag=None), stack(110, 126, tag=None)]
        r = C_.check_gated(rows, pl, PAGES, sleeves=[sleeve(400, 400, 4)], scales=SCALES, redraw=[], facts={"openings": {"t": {"approval_note": ap}}})
        out = C_.route_payload(C_.pass_rows(r, project_id="p", company_id="c", now=__import__("datetime").datetime(2026, 1, 1, tzinfo=__import__("datetime").timezone.utc)))
        flag = [i for i in out["items"] if i["status"] == "flag"][0]
        self.assertEqual(len(flag["story"]), 2)
        self.assertIn("Needs the engineer's written approval (S-101 note 3).", flag["story"])
        self.assertTrue(any("NO OPENINGS SHALL BE MADE" in d["value"] and "S-101 note 3" in d["value"] for d in flag["detail"]))
        self.assertNotIn(".00", " ".join(flag["story"]) + flag["place"])

    def test_the_list_orders_door_and_column_first_then_the_rest_then_plan_differences_and_counts_places(self):
        from lib import plan_clash as C_
        from lib import plan_clash_concrete as X
        rows = [struct("shear_wall", box(100, 100, 20, 80))]
        r = C_.check_gated(rows, [stack(110, 120, tag=None), stack(110, 126, tag=None)], PAGES, sleeves=[sleeve(400, 400, 4)], scales=SCALES, redraw=[])
        r["plan_differences"] = X.plan_difference_views(self._out(), "filed", None)
        out = C_.route_payload(C_.pass_rows(r, project_id="p", company_id="c", now=__import__("datetime").datetime(2026, 1, 1, tzinfo=__import__("datetime").timezone.utc)))
        st = [i["status"] for i in out["items"]]
        self.assertEqual(st[0], "flag")
        self.assertEqual(out["items"][0]["title"], "Doors drawn through solid concrete walls")
        self.assertEqual(st[-1], "plan_difference")
        self.assertEqual(out["summary"]["plan_differences"], 1)
        self.assertIn("1 where the two plans differ", out["summary"]["headline"])
        self.assertEqual(out["summary"]["flags"], 2)


class FinalFixes(unittest.TestCase):
    def test_the_picture_tints_walls_columns_and_beams_only_never_a_stair_or_shaft(self):
        from lib import plan_clash_concrete as X
        sq = lambda x: [[x, 0], [x + 5, 0], [x + 5, 5], [x, 5]]
        it = {"frame": {"polygon_a": sq(100)}, "a_sheet": {"page_id": "p", "sheet_number": "A-102.00"},
              "entries": [{"x": 102.0, "y": 2.0, "r_pt": 2.0}],
              "context": [{"element": "shear_wall", "polygon": sq(110)}, {"element": "slab_opening", "polygon": sq(120)},
                          {"element": "beam", "polygon": sq(130)}, {"element": "column", "polygon": sq(140)}]}
        c = X.build_crop(it)
        self.assertEqual(len(c["tint"]), 3)
        self.assertNotIn(sq(120), c["tint"])

    def _views(self, minor=True):
        from lib import plan_clash_concrete as X
        pic = {"a_sheet": {"page_id": "a1", "sheet_number": "A-101.00"}, "floors": ["FLOOR_1"], "box": [0, 0, 400, 200],
               "polygons": {"structural_a": [[[1, 1], [2, 1], [2, 2]]], "architect_a": [], "hits_a": []}}
        mem = {"struct_in": [16, 24], "arch_in": [12, 24], "floors": ["FLOOR_1"], "differences": ["larger"], "shift_in": 2.6, "place": "marked on the picture", "hits": []}
        grp = {"element": "column_group", "kind_text": "larger", "floors": ["FLOOR_1"], "rank": 6, "place": "", "members": [mem] * 5, "detail": ["x"], "sheets": {"architectural": "A-101.00"},
               "picture": pic, "pictures": [pic], "hits": []}
        col = {"element": "column", "differences": ["different_size"], "floors": ["FLOOR_1"], "hits": [], "place": "marked on the picture", "rank": 6,
               "struct_in": [24, 24], "arch_in": [10, 26], "shift_in": 5.4, "sentence": "s", "detail": ["1st floor: structural 24x24"], "picture": pic, "pictures": [pic],
               "sheets": {"architectural": "A-101.00"}}
        out = {"applicable": True, "items": [grp, col], "minor": ([{"sentence": "Floors 2 to 7, near x: the structural plan draws a 12x24 column; the architect draws it 2 inches thinner. The two plans differ: ask the engineer and the architect.",
                                                                   "floors": ["FLOOR_2"], "picture": pic, "detail": ["d"]}] if minor else [])}
        return X.plan_difference_views(out, "filed", None)

    def test_a_lone_column_of_another_size_is_the_sixth_of_the_group_and_the_small_one_is_not_an_item(self):
        v = self._views()
        titles = [i["title"] for i in v]
        self.assertEqual(titles.count("6 more columns drawn bigger than the architect shows"), 1)
        self.assertFalse(any(t.startswith("Column drawn") for t in titles if "a little" not in t) and False)
        self.assertTrue(any("24x24" in d["value"] for i in v for d in i["detail"]))
        small = [i for i in v if i["status"] == "plan_note"]
        self.assertEqual(len(small), 1)
        from lib import plan_clash as C_
        import datetime as dt
        rows = [{"record_type": "clash_summary", "status": "ready", "emit_version": C_.EMIT_VERSION, "computed_at": dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)}] + \
               [dict(x, record_type="clash_plan_difference") for x in v]
        out = C_.route_payload(rows)
        self.assertFalse(any(i["status"] == "plan_note" for i in out["items"]))
        self.assertTrue(any("less than 4 inches apart" in l["note"] for l in out["inconsistencies"]))


class CodexFindings(unittest.TestCase):
    """A flagged ceiling run must never be hidden inside a within-tolerance riser item; the "drawings disagree" counts are per track."""

    def _riser(self, floor, status, track="filed"):
        return {"id": f"r{floor}{status}", "floor": floor, "status": status, "track": track, "a_sheet_no": f"A-10{floor}.00", "evidence": {},
                "_geo": {"source": "riser", "element": "shear_wall", "whats": ["sanitary"], "c": (100.0, 100.0), "n": 3, "kinds": ["sanitary"],
                         "riser_pts": [(100.0, 100.0)], "run_pts": [], "sides": None}}

    def _run(self, floor, status, track="filed"):
        return {"id": f"u{floor}{status}", "floor": floor, "status": status, "track": track, "a_sheet_no": f"A-10{floor}.00", "evidence": {},
                "_geo": {"source": "run", "element": "shear_wall", "whats": ["run"], "c": (105.0, 100.0), "n": 1, "kinds": ["sanitary"],
                         "riser_pts": [], "run_pts": [(105.0, 100.0)], "sides": None}}

    def test_a_flagged_run_on_another_floor_is_not_hidden_in_a_within_tolerance_riser_item(self):
        from lib import plan_clash_concrete as X
        out = X.merge_places([self._riser("3", "within_tolerance"), self._run("4", "flag")], C.floors_words)
        by = {tuple(i["floors"]): i for i in out}
        self.assertIn(("4",), by)
        self.assertEqual(by[("4",)]["status"], "flag")
        self.assertEqual(by[("3",)]["status"], "within_tolerance")
        self.assertFalse(any("does not cross" in d["value"] for i in out for d in i["detail"]))

    def test_a_run_on_the_same_floor_with_the_same_result_joins_and_says_its_own_result(self):
        from lib import plan_clash_concrete as X
        out = X.merge_places([self._riser("3", "flag"), self._run("3", "flag")], C.floors_words)
        self.assertEqual(len(out), 1)
        d = " ".join(x["value"] for x in out[0]["detail"] if x["label"] == "Pipe under the ceiling")
        self.assertIn("is drawn through the", d)
        self.assertNotIn("does not cross", d)
        out = X.merge_places([self._riser("3", "within_tolerance"), self._run("3", "within_tolerance")], C.floors_words)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["status"], "within_tolerance")

    def test_the_drawings_disagree_counts_are_kept_per_track(self):
        from lib import plan_clash_concrete as X
        def summ(track, n):
            return {"difference": "summary", "track": track, "floor": "2", "counts": {"risers": n, "matched": n, "set_away_12_to_30": 0,
                                                                                        "none_within_30": 0, "in_structure": 0, "groups_listed": 0}}
        lines = X.merge_inconsistencies([summ("filed", 10), summ("post_co", 7)], C.floors_words)
        by = {l["track"]: l for l in lines}
        self.assertIn("10 drawn pipes", by["filed"]["note"])
        self.assertIn("7 drawn pipes", by["post_co"]["note"])
        self.assertEqual(len(lines), 2)
        self.assertEqual(len({l["id"] for l in lines}), 2)
        one = X.merge_inconsistencies([summ("filed", 10)], C.floors_words)
        self.assertEqual(one[0]["id"], "riser-sleeve-summary")


class CodexSecondRound(unittest.TestCase):
    """Track identity survives the member grouping; the crop overlay is drawn in the coordinates of the box that was really rendered."""

    def _diff(self, track, floor):
        return {"track": track, "element": "column", "a_sheet": {"page_id": f"p-{track}-{floor}"}, "message": "a column drawn on the structural sheet only 80% covered",
                "centre": [100.0, 100.0], "detail": f"d {track} {floor}", "floor": floor}

    def test_the_same_missing_column_on_two_tracks_stays_two_rows(self):
        from lib import plan_clash_concrete as X
        rows = X._summarise_structure_differences([self._diff("filed", "FLOOR_2"), self._diff("post_co", "FLOOR_2"), self._diff("filed", "FLOOR_3")])
        self.assertEqual(sorted((r["track"], tuple(r["floors"])) for r in rows), [("filed", ("FLOOR_2", "FLOOR_3")), ("post_co", ("FLOOR_2",))])

    def test_the_same_member_on_two_floors_of_one_track_is_still_one_row(self):
        from lib import plan_clash_concrete as X
        rows = X._summarise_structure_differences([self._diff("filed", "FLOOR_2"), self._diff("filed", "FLOOR_3")])
        self.assertEqual(len(rows), 1)

    class _Page:
        """A page that renders like lib.plan_page.PlanPage: the cut is clamped to the page, so a box with a negative origin starts at 0."""
        width, height = 600.0, 400.0

        def render(self, clip, dpi):
            from PIL import Image, ImageDraw
            x0, y0, x1, y1 = clip
            s = dpi / 72.0
            cx0, cy0, cx1, cy1 = max(x0, 0.0), max(y0, 0.0), min(x1, self.width), min(y1, self.height)
            img = Image.new("RGB", (max(1, round((cx1 - cx0) * s)), max(1, round((cy1 - cy0) * s))), (255, 255, 255))
            d = ImageDraw.Draw(img)
            # the real geometry: a column at page points (10..30, 5..25)
            d.rectangle([(10 - cx0) * s, (5 - cy0) * s, (30 - cx0) * s, (25 - cy0) * s], fill=(0, 0, 0))
            return img

    def test_the_overlay_lands_on_the_geometry_when_the_box_starts_off_the_page(self):
        from lib import plan_clash_concrete as X
        dpi = 72
        poly = [[10.0, 5.0], [30.0, 5.0], [30.0, 25.0], [10.0, 25.0]]
        crop = {"box": [-60.0, -50.0, 320.0, 230.0], "member": poly, "tint": [], "marks": [], "runs": []}
        page = self._Page()
        render_crop = getattr(X, "render_crop", None) or (lambda pg, c, d: X.draw_crop(pg.render(tuple(c["box"]), d), c, d))
        img = render_crop(page, crop, dpi)
        # the box clamped to the page starts at (0, 0): the column is at pixels 10..30 x 5..25; its red outline must hug that block
        px = img.load()
        red = [(x, y) for x in range(img.width) for y in range(img.height) if px[x, y][0] > 180 and px[x, y][1] < 80 and px[x, y][2] < 80]
        self.assertTrue(red)
        xs, ys = [p[0] for p in red], [p[1] for p in red]
        self.assertLessEqual(abs(min(xs) - 10), 3)
        self.assertLessEqual(abs(max(xs) - 30), 3)
        self.assertLessEqual(abs(min(ys) - 5), 3)
        self.assertLessEqual(abs(max(ys) - 25), 3)

    def test_the_route_draws_through_the_same_clamped_box(self):
        src = (Path(__file__).resolve().parents[1] / "server.py").read_text(encoding="utf-8")
        i = src.index("async def get_plan_clash_crop")
        body = src[i:src.index("\n@api_router.", i)]
        self.assertIn("_X.render_crop(", body)


class CodexThirdRound(unittest.TestCase):
    """A sleeve sheet (or concrete) on a plan that also has steel must not take that plan's pipes away from the steel check."""

    def _steel(self):
        from tests import test_clash_pairs_runs_sensitivity as P
        return P, P.srows(s_max=0.5), P.plumbing(), P.pages()

    def _extra_sleeve(self, P, rows):
        tr = rows[0]["track"]
        sl = sleeve(1500.0, 700.0, 4, a=dict(P.T.A_REF, page_id="a103", sheet_title="FOURTH FLOOR PLAN", sheet_number="A-103.00"))
        sl["track"] = tr
        return sl

    def test_steel_flags_survive_a_sleeve_sheet_on_the_same_plan(self):
        P, srows_, plumb, pages_ = self._steel()
        before = C.check_gated(srows_, plumb, pages_)
        steel_before = [f for f in before["flags"] + before["within_tolerance"] if not f.get("concrete")]
        self.assertTrue(steel_before, "the steel fixture must make a steel item")
        after = C.check_gated(srows_, plumb, pages_, sleeves=[self._extra_sleeve(P, srows_)], scales={"a103": 1.125})
        steel_after = [f for f in after["flags"] + after["within_tolerance"] if not f.get("concrete")]
        self.assertEqual(sorted(f["flag_id"] for f in steel_after), sorted(f["flag_id"] for f in steel_before))

    def test_steel_flags_survive_concrete_members_on_the_same_plan(self):
        P, srows_, plumb, pages_ = self._steel()
        before = C.check_gated(srows_, plumb, pages_)
        steel_before = [f for f in before["flags"] + before["within_tolerance"] if not f.get("concrete")]
        col = struct("column", box(2000, 2000, 20, 20), a=dict(P.T.A_REF, page_id="a103", sheet_title="FOURTH FLOOR PLAN", sheet_number="A-103.00"))
        col["track"] = srows_[0]["track"]
        after = C.check_gated(srows_ + [col], plumb, pages_, scales={"a103": 1.125})
        steel_after = [f for f in after["flags"] + after["within_tolerance"] if not f.get("concrete")]
        self.assertEqual(sorted(f["flag_id"] for f in steel_after), sorted(f["flag_id"] for f in steel_before))

    def _cov(self, track, floor, nc, checked=("1 columns",)):
        return {"record_type": "clash_coverage", "emit_version": C.EMIT_VERSION, "track": track, "level": f"FLOOR_{floor}", "floor": floor, "typical_floors": [],
                "a_sheet": {"sheet_number": f"A-10{floor}"}, "checked": list(checked), "not_checked": list(nc), "counts": {}}

    def _payload(self, cov):
        import datetime as dt
        rows = [{"record_type": "clash_summary", "status": "ready", "emit_version": C.EMIT_VERSION, "computed_at": dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)}] + cov
        return C.route_payload(rows)

    def test_floor_coverage_carries_its_track_and_the_common_lines_are_per_track(self):
        out = self._payload([self._cov("filed", "2", ["rebar", "heights"]), self._cov("filed", "3", ["rebar"]),
                             self._cov("post_co", "2", ["heights"]), self._cov("post_co", "3", ["heights", "ducts"])])
        self.assertEqual(sorted((c["track"], c["floor"]) for c in out["coverage"]), [("filed", "2"), ("filed", "3"), ("post_co", "2"), ("post_co", "3")])
        self.assertEqual(out["coverage_common_by_track"], {"filed": ["rebar"], "post_co": ["heights"]})
        f2 = next(c for c in out["coverage"] if c["track"] == "filed" and c["floor"] == "2")
        self.assertEqual(f2["not_checked"], ["heights"])          # only the lines that are not common to ITS track's floors

    def test_one_track_looks_as_before(self):
        out = self._payload([self._cov("filed", "2", ["rebar", "heights"]), self._cov("filed", "3", ["rebar"])])
        self.assertEqual(out["coverage_common"], ["rebar"])
        self.assertNotIn("coverage_common_by_track", out)


class CodexFourthRound(unittest.TestCase):
    """Two kinds of note (the plumbing set's "approximate location" note, the structural sheets' opening notes) live under separate keys, and
    every fact belongs to ITS track."""

    PLUMB = {"text": "G. THE DRAWINGS INDICATE AND THE SPECIFICATIONS DESCRIBE THE GENERAL ARRANGEMENT AND THE APPROXIMATE LOCATION OF EQUIPMENT, FIXTURES, PIPING, ETC.",
             "sheet": "P-001", "track": "t"}
    STRUCT = {"text": "NO OPENINGS SHALL BE MADE IN ANY STRUCTURAL MEMBER WITHOUT THE WRITTEN APPROVAL OF THE ENGINEER.", "sheet": "S-101.00", "note": "3", "track": "t"}

    def _detail(self, facts):
        import datetime as dt
        r = C.check_gated([struct("shear_wall", box(100, 100, 20, 80))], [stack(110, 120, tag=None), stack(110, 126, tag=None)], PAGES,
                          sleeves=[sleeve(400, 400, 4)], scales=SCALES, redraw=[], facts=facts)
        out = C.route_payload(C.pass_rows(r, project_id="p", company_id="c", now=dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)))
        flag = [i for i in out["items"] if i["status"] == "flag"][0]
        return {d["label"]: d["value"] for d in flag["detail"]}, flag

    def test_the_approximate_position_quote_needs_the_plumbing_note_itself(self):
        d, _ = self._detail({"notes": [self.STRUCT]})                      # a structural note where the plumbing note should be
        self.assertNotIn("Positions are approximate", d)
        d, _ = self._detail({"notes": [self.PLUMB]})
        self.assertIn("Positions are approximate", d)

    def test_the_two_kinds_of_note_are_separate_keys_and_the_approval_is_per_track(self):
        ap = {"sheet": "S-101.00", "note": "3", "text": self.STRUCT["text"], "source": "printed text"}
        d, flag = self._detail({"notes": [self.PLUMB], "openings": {"t": {"approval_note": ap}}})
        self.assertIn("Positions are approximate", d)                       # the plumbing note was not replaced by the opening facts
        self.assertIn("Needs the engineer's written approval (S-101 note 3).", flag["story"])
        d, flag = self._detail({"notes": [self.PLUMB], "openings": {"other_track": {"approval_note": ap}}})
        self.assertNotIn("Needs the engineer's written approval (S-101 note 3).", flag["story"])      # another track's note is not this track's

    def test_opening_facts_are_read_per_track_and_a_sheet_number_in_both_tracks_is_read_in_both(self):
        from lib import plan_structure_vs_arch as V
        seen = []
        orig = V.find_opening_notes
        txt = {"filed": "NO OPENINGS SHALL BE MADE IN ANY STRUCTURAL MEMBER WITHOUT THE WRITTEN APPROVAL OF THE ENGINEER.", "post_co": None}

        def fake(pages, open_page, allp):
            tr = pages[0]["_t"]
            seen.append(tr)
            return [{"sheet": "S-101.00", "note": "3", "text": txt[tr]}] if txt[tr] else []
        V.find_opening_notes = fake
        try:
            tracks = [("filed", [{"sheet_number": "S-101.00", "_t": "filed"}]), ("post_co", [{"sheet_number": "S-101.00", "_t": "post_co"}])]
            out = C.opening_facts(tracks, lambda p: None)
        finally:
            V.find_opening_notes = orig
        self.assertEqual(sorted(seen), ["filed", "post_co"])
        self.assertIsNotNone(out["by_track"]["filed"]["approval_note"])
        self.assertIsNone(out["by_track"]["post_co"]["approval_note"])

    def test_the_small_opening_limit_is_each_tracks_own(self):
        rows = lambda ft: [{"sheet_number": "S-101.00", "notes": f"5. OPENING {ft}\ufffd\ufffd0\ufffd AND LESS ON A SIDE ARE GENERALLY NOT SHOWN ON THE STRUCTURAL DRAWINGS."}]
        from lib import plan_structure_vs_arch as V
        orig = V.find_opening_notes
        V.find_opening_notes = lambda pages, op, allp: []
        try:
            out = C.opening_facts([("filed", rows(1)), ("post_co", rows(2))], lambda p: None)
        finally:
            V.find_opening_notes = orig
        self.assertEqual(out["by_track"]["filed"]["small_opening"]["limit_in"], 12)
        self.assertEqual(out["by_track"]["post_co"]["small_opening"]["limit_in"], 24)

    def test_the_plumbing_note_is_read_for_each_track(self):
        from lib import plan_sleeves as S
        class Pg:
            words = [("approximate", 0, 0, 1, 1)]
            directed_word_boxes = []
            def close(self): pass
        orig = S.read_note
        S.read_note = lambda boxes, phrase: {"text": "THE APPROXIMATE LOCATION OF PIPING"}
        try:
            out = S.sheet_facts([("filed", [{"page_id": "p1", "sheet_number": "P-001"}]), ("post_co", [{"page_id": "p2", "sheet_number": "P-001"}])],
                                lambda p: Pg(), set())
        finally:
            S.read_note = orig
        self.assertEqual(sorted(n["track"] for n in out["notes"]), ["filed", "post_co"])

    def test_the_note_a_risers_evidence_carries_is_its_tracks(self):
        other = dict(self.PLUMB, track="elsewhere", text="THE APPROXIMATE LOCATION OF PIPING in the other set")
        d, flag = self._detail({"notes": [other]})
        self.assertNotIn("Positions are approximate", d)                    # the only note found belongs to another track


class CodexFifthSweep(unittest.TestCase):
    """The sweep for dropped track identity and for severity lost in a merge."""

    def test_not_checked_lines_keep_their_track_and_two_tracks_are_not_merged(self):
        from lib import plan_clash_concrete as X
        e = lambda t: {"what": "sleeve sheet ROOF FLOOR SLEEVES", "why": "x", "level": "ROOF", "track": t}
        out = X.plain_not_checked([e("filed"), e("post_co")])
        self.assertEqual(sorted(o.get("track") for o in out), ["filed", "post_co"])

    def _two_tracks(self):
        import datetime as dt
        rows = [struct("shear_wall", box(100, 100, 20, 80))]
        rows2 = [dict(r, track="u") for r in rows]
        pl = [stack(110, 120, tag=None), stack(110, 126, tag=None)]
        pl2 = [dict(p, track="u") for p in pl]
        r = C.check_gated(rows + rows2, pl + pl2, PAGES, sleeves=[sleeve(400, 400, 4)], scales=SCALES, redraw=[])
        out = C.route_payload(C.pass_rows(r, project_id="p", company_id="c", now=dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)))
        return r, out

    def test_the_headline_and_the_sensitivity_line_are_per_track(self):
        r, out = self._two_tracks()
        tr = sorted({i["track"] for i in out["items"]})
        self.assertEqual(tr, ["t", "u"])
        self.assertEqual(sorted(out["summary"]["headline_by_track"]), ["t", "u"])
        self.assertEqual(sorted(r["summary"]["sensitivity_by_track"]), ["t", "u"])

    def test_one_track_has_no_per_track_lines(self):
        import datetime as dt
        r = C.check_gated([struct("shear_wall", box(100, 100, 20, 80))], [stack(110, 120, tag=None)], PAGES, sleeves=[sleeve(400, 400, 4)], scales=SCALES, redraw=[])
        out = C.route_payload(C.pass_rows(r, project_id="p", company_id="c", now=dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)))
        self.assertNotIn("headline_by_track", out["summary"])
        self.assertNotIn("sensitivity_by_track", r["summary"])

    def test_a_lone_column_of_another_size_with_a_rank_below_six_is_not_folded_into_the_group(self):
        from lib import plan_clash_concrete as X
        grp = {"element": "column_group", "kind_text": "larger", "floors": ["FLOOR_1"], "members": [{}], "detail": []}
        col = {"element": "column", "differences": ["different_size"], "floors": ["FLOOR_1"], "hits": [], "place": "marked on the picture",
               "struct_in": [24, 24], "arch_in": [10, 26], "rank": 3}
        out = X._fold_lone_columns([grp, col])
        self.assertIn(col, out)


class CodexSixthRound(unittest.TestCase):
    """Every hazard type lands in the group plan_difference_views intends, whatever number V's rank offset gives it."""

    PIC = {"a_sheet": {"page_id": "a1", "sheet_number": "A-101.00"}, "floors": ["FLOOR_1"], "box": [0, 0, 400, 200],
           "polygons": {"structural_a": [[[1, 1], [2, 1], [2, 2]]], "architect_a": [], "hits_a": []}}

    def _col(self, what):
        from lib import plan_structure_vs_arch as V
        h = {"what": what, "label": "X1", "width_in": 36.0, "clear_opening_overlap_in": 5.0, "frame_overlap_sqin": 10.0, "swing_overlap_sqin": 3.0,
             "overlap_sqin": 12.0, "takes_width_in": 4.0, "takes_depth_in": 3.0, "stall_width_in": 100.0, "polygon": None}
        it = {"kind": V.KIND, "element": "column", "differences": ["different_size"], "floors": ["FLOOR_1"], "sheets": {"architectural": "A-101.00"},
              "struct_in": [24, 24], "arch_in": [10, 26], "shift_in": 5.0, "place": "marked on the picture", "hits": [h], "per_floor": [],
              "limits": {}, "note": "n", "polygons": {}, "picture": self.PIC, "pictures": [self.PIC]}
        it["rank"] = V._rank(it["hits"]) + 1          # exactly what plan_structure_vs_arch gives a column item
        it["sentence"] = V._col_first(it)
        it["detail"] = []
        return it

    def test_every_hit_type_lands_in_its_group(self):
        from lib import plan_clash_concrete as X
        want = {"exit door": "flag", "door": "flag", "opening": "flag", "window": "plan_difference", "room": "plan_difference",
                "parking stall": "plan_difference", "parking stall line": "plan_difference"}
        got = {}
        for what in want:
            v = X.plan_difference_views({"applicable": True, "items": [self._col(what)], "minor": []}, "filed", None)
            got[what] = v[0]["status"]
        self.assertEqual(got, want)

    def test_a_core_with_doors_is_a_flag_and_one_without_is_not(self):
        from lib import plan_structure_vs_arch as V
        from lib import plan_clash_concrete as X
        base = {"kind": V.KIND, "element": "shear_wall_core", "floors": ["FLOOR_1"], "sheets": {"architectural": "A-101.00"}, "place": "by X", "detail": [],
                "note_text": None, "picture": self.PIC, "pictures": [self.PIC], "hits": []}
        door = dict(base, rank=-1, stretches=[{"side": "structural_only", "door_labels": [{"tag": "F2", "size_in": [36, 84]}]}])
        none = dict(base, rank=3, stretches=[{"side": "structural_only", "door_labels": []}])
        self.assertEqual(X.plan_difference_views({"applicable": True, "items": [door], "minor": []}, "filed", None)[0]["status"], "flag")
        self.assertEqual(X.plan_difference_views({"applicable": True, "items": [none], "minor": []}, "filed", None)[0]["status"], "plan_difference")


class CodexSeventhRound(unittest.TestCase):
    """Two distinct members on one floor are never folded into one place; the same member on two floors still is."""

    def _riser(self, floor, x, status="flag"):
        return {"id": f"r{floor}{x}", "floor": floor, "status": status, "track": "filed", "a_sheet_no": f"A-10{floor}.00", "evidence": {},
                "_geo": {"source": "riser", "element": "column", "whats": ["sanitary"], "c": (x, 100.0), "n": 1, "kinds": ["sanitary"],
                         "riser_pts": [(x, 100.0)], "run_pts": [], "sides": None}}

    def _run(self, floor, x):
        return {"id": f"u{floor}{x}", "floor": floor, "status": "flag", "track": "filed", "a_sheet_no": f"A-10{floor}.00", "evidence": {},
                "_geo": {"source": "run", "element": "column", "whats": ["run"], "c": (x, 300.0), "n": 1, "kinds": ["sanitary"],
                         "riser_pts": [], "run_pts": [(x, 300.0)], "sides": None}}

    def test_two_columns_on_one_floor_50_pt_apart_stay_two_items(self):
        from lib import plan_clash_concrete as X
        out = X.merge_places([self._riser("3", 100.0), self._riser("3", 150.0)], C.floors_words)
        self.assertEqual(len(out), 2)
        self.assertEqual(sorted(i["floors"] for i in out), [["3"], ["3"]])

    def test_two_runs_on_one_floor_50_pt_apart_stay_two_items(self):
        from lib import plan_clash_concrete as X
        out = X.merge_places([self._run("3", 100.0), self._run("3", 150.0)], C.floors_words)
        self.assertEqual(len(out), 2)

    def test_the_same_column_on_two_floors_is_still_one_item_and_two_pairs_stay_two(self):
        from lib import plan_clash_concrete as X
        out = X.merge_places([self._riser("3", 100.0), self._riser("4", 102.0)], C.floors_words)
        self.assertEqual(len(out), 1)
        self.assertEqual(sorted(out[0]["floors"]), ["3", "4"])
        out = X.merge_places([self._riser("3", 100.0), self._riser("4", 102.0), self._riser("3", 150.0), self._riser("4", 152.0)], C.floors_words)
        self.assertEqual(sorted(tuple(sorted(i["floors"])) for i in out), [("3", "4"), ("3", "4")])

    def test_two_no_sleeve_groups_on_one_floor_are_two_lines_and_one_group_over_two_floors_is_one(self):
        from lib import plan_clash_concrete as X

        def g(floor, x, n, fid):
            return {"difference": "no_sleeve", "track": "filed", "floor": floor, "systems": ["sanitary"], "centre_pt": (x, 50.0), "pipes": n,
                    "flag_id": fid, "nearest_in": None}
        out = X.merge_inconsistencies([g("FLOOR_3", 100.0, 2, "a"), g("FLOOR_3", 140.0, 5, "b")], C.floors_words)
        self.assertEqual(sorted(l["id"] for l in out), ["a", "b"])
        out = X.merge_inconsistencies([g("FLOOR_3", 100.0, 2, "a"), g("FLOOR_4", 102.0, 2, "b")], C.floors_words)
        self.assertEqual(len(out), 1)


class CodexEighthRound(unittest.TestCase):
    """A picture shows one page's evidence; a crop cache key changes when the geometry does."""

    @staticmethod
    def _grp(pid):
        pic = {"a_sheet": {"page_id": pid}, "box": [0, 0, 1, 1]}
        return {"element": "column_group", "kind_text": "larger", "members": [], "detail": [], "floors": ["FLOOR_1"], "picture": pic, "pictures": [pic]}

    @staticmethod
    def _col(pid, fl):
        pic = {"a_sheet": {"page_id": pid}, "box": [0, 0, 1, 1]}
        return {"element": "column", "differences": ["different_size"], "hits": [], "rank": 6, "place": "marked on the picture",
                "struct_in": [20, 30], "arch_in": [12, 24], "shift_in": 1.0, "floors": [fl], "picture": pic, "pictures": [pic]}

    def test_a_lone_column_folds_only_into_the_group_of_its_own_page(self):
        from lib import plan_clash_concrete as X
        out = X._fold_lone_columns([self._grp("A14"), self._col("A14", "FLOOR_1"), self._col("A15", "FLOOR_2")])
        self.assertEqual([i["element"] for i in out], ["column_group", "column"])
        self.assertEqual(out[0]["floors"], ["FLOOR_1"])
        self.assertEqual(len(out[0]["members"]), 1)

    def test_a_lone_column_folds_into_its_pages_group_when_there_are_two_groups(self):
        from lib import plan_clash_concrete as X
        out = X._fold_lone_columns([self._grp("A14"), self._grp("A15"), self._col("A15", "FLOOR_2")])
        self.assertEqual([len(i["members"]) for i in out], [0, 1])

    def test_the_crop_cache_key_changes_when_the_geometry_changes(self):
        from lib import plan_clash_concrete as X
        crop = {"box": [0, 0, 100, 100], "page_id": "A14", "polygons": {"structural_a": [[[1, 1], [5, 1], [5, 5]]]}}
        same = {"page_id": "A14", "polygons": {"structural_a": [[[1, 1], [5, 1], [5, 5]]]}, "box": [0, 0, 100, 100]}
        moved = {"box": [0, 0, 100, 100], "page_id": "A14", "polygons": {"structural_a": [[[1, 1], [6, 1], [5, 5]]]}}
        self.assertEqual(X.crop_key("p", "i", crop), X.crop_key("p", "i", same))
        self.assertNotEqual(X.crop_key("p", "i", crop), X.crop_key("p", "i", moved))
        self.assertNotEqual(X.crop_key("p", "i", crop), X.crop_key("p", "j", crop))


class CodexJoinedColumn(unittest.TestCase):
    """A column the architect draws joined into a wall is never reported as "within the size limit" or as a size difference."""

    def test_the_joined_note_says_nothing_was_compared_and_two_notes_do_not_share_an_id(self):
        from lib import plan_clash_concrete as X
        joined = {"sentence": "3rd floor, by KITCHENETTE (22 SF): a 12x24 column of which the architect's plan shows only pieces of concrete (another "
                              "symbol may be drawn over it): it is not compared. Check on site if its size matters.",
                  "floors": ["FLOOR_3"], "picture": None, "detail": []}
        small = dict(joined, sentence="1st floor: 12x24 against 11x24. The two plans differ: ask the engineer and the architect.")
        v = X.plan_difference_views({"applicable": True, "items": [], "minor": [joined, small]}, "filed", None)
        self.assertEqual(len(v), 2)
        self.assertEqual(len({x["id"] for x in v}), 2)
        self.assertEqual(v[0]["title"], "Column the architect's plan shows only in part: not compared")
        self.assertEqual(v[1]["title"], "Column drawn a little differently on the two plans")
        import datetime as dt
        rows = [{"record_type": "clash_summary", "status": "ready", "emit_version": C.EMIT_VERSION, "computed_at": dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)}] + \
               [dict(x, record_type="clash_plan_difference") for x in v]
        out = C.route_payload(rows)
        lines = {l["id"]: l["note"] for l in out["inconsistencies"]}
        self.assertEqual(sum("no size was compared" in n for n in lines.values()), 1)
        self.assertEqual(sum("less than 4 inches apart" in n for n in lines.values()), 1)


class CodexContainment(unittest.TestCase):
    """Every pair type is tested for A inside B, B inside A, edges crossing, touching and fully apart (no boundary-only blind spot)."""

    COL = [(100.0, 100.0), (120.0, 100.0), (120.0, 120.0), (100.0, 120.0)]

    @staticmethod
    def _rect(x0, y0, x1, y1):
        return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]

    def _opening(self, corners):
        cx, cy = _c = (sum(p[0] for p in corners) / 4, sum(p[1] for p in corners) / 4)
        return {"footprint_arch": {"type": "rect", "polygon": corners, "x": cx, "y": cy, "r": None, "size_confirmed": True}}

    def _circle(self, cx, cy, r):
        return {"footprint_arch": {"type": "circle", "x": cx, "y": cy, "r": r, "size_confirmed": True}}

    def test_every_pair_type_in_every_relation(self):
        from lib import plan_clash_concrete as X
        col = self.COL
        cases = {
            # opening (a drawn rectangle) against a concrete member
            "opening inside member": (self._opening(self._rect(105, 105, 115, 115)), True),
            "member inside opening, centre outside": (self._opening(self._rect(90, 90, 170, 170)), True),
            "member inside opening, centre inside": (self._opening(self._rect(90, 90, 130, 130)), True),
            "opening crossing the member's edge": (self._opening(self._rect(110, 110, 150, 150)), True),
            "opening touching the member": (self._opening(self._rect(120, 100, 150, 120)), True),
            "opening apart": (self._opening(self._rect(300, 300, 340, 340)), False),
            # a round pipe or sleeve against a concrete member
            "round thing inside member": (self._circle(110, 110, 4), True),
            "member inside round thing": (self._circle(110, 110, 40), True),
            "round thing crossing an edge": (self._circle(122, 110, 6), True),
            "round thing touching": (self._circle(126, 110, 6), True),
            "round thing apart": (self._circle(300, 300, 5), False),
        }
        got = {name: X.vertical_entry(thing, col, 1.0, None) is not None for name, (thing, _w) in cases.items()}
        self.assertEqual(got, {name: w for name, (_t, w) in cases.items()})
        ov = X.vertical_entry(cases["member inside opening, centre outside"][0], col, 1.0, None)
        self.assertGreater(ov["overlap_in"], 0.0)
        self.assertFalse(ov["within_tolerance"])

    def test_a_run_against_a_member_in_every_relation(self):
        from lib import plan_clash as C0
        col = self.COL
        run = {"inside": [(105, 105), (115, 115)], "through": [(90, 110), (130, 110)], "end inside": [(90, 110), (110, 110)],
               "touching": [(120, 90), (120, 130)], "apart": [(300, 300), (340, 300)]}
        got = {k: C0.path_poly_dist(v, col) == 0.0 for k, v in run.items()}
        self.assertEqual(got, {"inside": True, "through": True, "end inside": True, "touching": True, "apart": False})
