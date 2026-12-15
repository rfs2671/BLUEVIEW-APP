"""A sheet number from a title block that was drawn, not typed.

The rule under test: the OCR reading of a geometrically found title strip is a
CANDIDATE, and becomes a sheet number only when an independent source agrees.
Everything here uses synthetic boxes and layouts; no real drawing is committed.
"""
from __future__ import annotations

import asyncio
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib import plan_extract as pe  # noqa: E402
from lib import plan_outlined_sheet as pos  # noqa: E402


def _box(text, h=20.0, cy=0.0, cx=0.0):
    return {"text": text, "h": h, "cy": cy, "cx": cx, "w": 50.0, "conf": 0.99}


def _read(number="A-101.00", text="PROPOSED1STFLOORPLAN", **kw):
    r = {"number": number, "text": text, "position": None, "side": "right",
         "claimed_by_other": False, "gap": False}
    r.update(kw)
    return r


LIST_IDX = {"A-101.00": 14, "A-102.00": 15}
LIST_TTL = {"A-101.00": "PROPOSED 1ST FLOOR PLAN", "A-102.00": "PROPOSED 2ND FLOOR PLAN"}


class TheTitleStripIsFoundByGeometry(unittest.TestCase):

    def _drawing(self, items):
        return [{"items": items}]

    def test_a_long_frame_rule_and_cell_rules_make_the_strip(self):
        W, H = 2592.0, 1728.0
        d = [("l", (2420, 0), (2420, H))]                       # frame rule
        d += [("l", (2420 + 5, y), (2560, y)) for y in range(100, 1700, 40)]
        s = pos.find_strips(self._drawing(d), W, H)
        self.assertEqual(s[0]["side"], "right")
        self.assertEqual(s[0]["bbox"][0], 2420)
        self.assertGreater(s[0]["cells"], 30)

    def test_no_long_rule_means_no_strip(self):
        W, H = 2592.0, 1728.0
        d = [("l", (2420, 0), (2420, 100))]
        self.assertEqual(pos.find_strips(self._drawing(d), W, H), [])


class OnlyTheTallestSheetIdIsTheSheetsOwn(unittest.TestCase):

    def test_the_sheet_number_beats_a_smaller_callout(self):
        got = pos.number_from_boxes([_box("A-101.00", h=60, cy=900),
                                     _box("A-301.00", h=20, cy=100),
                                     _box("14 OF 35", h=20, cy=950)])
        self.assertEqual(got["number"], "A-101.00")
        self.assertEqual(got["position"], (14, 35))

    def test_two_ids_of_one_size_give_no_number(self):
        got = pos.number_from_boxes([_box("A-101.00", h=60), _box("A-102.00", h=58)])
        self.assertIsNone(got["number"])
        self.assertEqual(got["why"], "title_block_names_two_sheet_ids")

    def test_an_id_inside_a_longer_box_is_not_the_whole_text(self):
        got = pos.number_from_boxes([_box("SEE A-301.00 FOR SECTION", h=60)])
        self.assertIsNone(got["number"])

    def test_no_id_at_all(self):
        self.assertEqual(pos.number_from_boxes([_box("DRAWING NO.")])["why"],
                         "no_sheet_id_in_title_block")


class OneSourceIsNeverEnough(unittest.TestCase):

    def decide(self, read, **kw):
        kw.setdefault("model_number", None)
        kw.setdefault("model_title", None)
        kw.setdefault("drawing_index", {})
        kw.setdefault("drawing_titles", {})
        return pos.decide(read, **kw)

    def test_ocr_alone_is_refused(self):
        n, proof, why = self.decide(_read())
        self.assertIsNone(n)
        self.assertEqual(why, "outlined:no_independent_evidence")

    def test_ocr_equal_to_the_models_title_answer(self):
        n, proof, why = self.decide(_read(), model_number="A-101.00")
        self.assertEqual(n, "A-101.00")
        self.assertEqual(proof["how"], ["ocr_equals_model_title_answer"])
        self.assertEqual(proof["reader"], pos.READER_VERSION)

    def test_a_model_answer_with_other_spacing_still_agrees(self):
        n, _p, _w = self.decide(_read(), model_number="A-101.00 ")
        self.assertEqual(n, "A-101.00")

    def test_the_model_naming_another_number_refuses_even_with_the_list(self):
        n, _p, why = self.decide(_read(), model_number="A-102.00",
                                 drawing_index=LIST_IDX, drawing_titles=LIST_TTL)
        self.assertIsNone(n)
        self.assertEqual(why, "outlined:disagrees_with_model_title_answer")

    def test_a_model_answer_that_is_not_a_sheet_id_is_not_a_disagreement(self):
        n, _p, _w = self.decide(_read(), model_number="2", drawing_index=LIST_IDX,
                                drawing_titles=LIST_TTL)
        self.assertEqual(n, "A-101.00")      # backed by the list and its title

    def test_the_lists_title_found_in_the_strip(self):
        n, proof, _w = self.decide(_read(), drawing_index=LIST_IDX, drawing_titles=LIST_TTL)
        self.assertEqual(n, "A-101.00")
        self.assertEqual(proof["how"], ["ocr_in_drawing_list_with_its_title"])

    def test_listed_but_the_title_is_not_in_the_strip_is_refused(self):
        n, _p, why = self.decide(_read(text="PROPOSED2NDFLOORPLAN"),
                                 drawing_index=LIST_IDX, drawing_titles=LIST_TTL)
        self.assertIsNone(n)
        self.assertEqual(why, "outlined:no_independent_evidence")

    def test_a_number_not_in_the_list_is_not_backed_by_it(self):
        n, _p, _w = self.decide(_read(number="A-177.00"), drawing_index=LIST_IDX,
                                drawing_titles=LIST_TTL)
        self.assertIsNone(n)

    def test_position_equal_to_the_lists_index(self):
        n, proof, _w = self.decide(_read(text="X", position=(14, 35)),
                                   drawing_index=LIST_IDX, drawing_titles={})
        self.assertEqual(n, "A-101.00")
        self.assertEqual(proof["how"], ["ocr_position_equals_drawing_list_index"])

    def test_a_list_index_two_sheets_share_proves_nothing(self):
        n, _p, _w = self.decide(_read(text="X", position=(14, 35)),
                                drawing_index={"A-101.00": 14, "A-999.00": 14},
                                drawing_titles={})
        self.assertIsNone(n)

    def test_gap_in_the_run_needs_a_matching_title(self):
        n, _p, _w = self.decide(_read(gap=True))                    # no title evidence
        self.assertIsNone(n)
        n, proof, _w = self.decide(_read(gap=True), model_title="PROPOSED 1ST FLOOR PLAN")
        self.assertEqual(n, "A-101.00")
        self.assertEqual(proof["how"], ["ocr_fits_gap_in_files_run_with_matching_title"])

    def test_a_short_title_is_not_evidence(self):
        n, _p, _w = self.decide(_read(text="PLANX", gap=True), model_title="PLAN")
        self.assertIsNone(n)

    def test_a_number_two_pages_claim_goes_to_neither(self):
        n, _p, why = self.decide(_read(claimed_by_other=True), model_number="A-101.00")
        self.assertIsNone(n)
        self.assertEqual(why, "outlined:number_claimed_by_another_page")

    def test_no_read_is_not_a_refusal(self):
        self.assertEqual(self.decide(None), (None, None, None))


class FitsAGap(unittest.TestCase):

    def test_between_neighbours_of_the_same_prefix(self):
        self.assertTrue(pos.fits_gap("A-105.00", "A-104.00", "A-106.00"))

    def test_outside_or_other_prefix_or_one_neighbour_is_not_a_gap(self):
        self.assertFalse(pos.fits_gap("A-107.00", "A-104.00", "A-106.00"))
        self.assertFalse(pos.fits_gap("S-105.00", "A-104.00", "A-106.00"))
        self.assertFalse(pos.fits_gap("A-105.00", None, "A-106.00"))


class TheDrawingListsTitles(unittest.TestCase):

    def _layout(self, lines):
        text = "\n".join(lines)
        return {"text": text, "blocks": [{"bbox": [0, 0, 1, 1], "lines": lines, "text": text}]}

    def test_three_line_and_glued_shapes(self):
        lines = ["13", "G-104.00", "LIFE SAFETY PLANS", "14", "A-101.00", "PROPOSED 1ST FLOOR PLAN",
                 "15", "A-102.00", "PROPOSED 2ND FLOOR PLAN", "16", "A-103.00", "THIRD",
                 "2S-001.00GENERAL NOTES", "3", "A-104.00", "4TH FLOOR"]
        got = pos.drawing_list_titles([self._layout(lines)])
        self.assertEqual(got["A-101.00"], "PROPOSED 1ST FLOOR PLAN")
        self.assertEqual(got["S-001.00"], "GENERAL NOTES")
        self.assertEqual(got["A-104.00"], "4TH FLOOR")

    def test_an_id_followed_by_a_number_has_no_title(self):
        lines = ["1", "A-101.00", "2", "A-102.00", "3", "A-103.00", "4", "A-104.00", "5", "A-105.00"]
        self.assertEqual(pos.drawing_list_titles([self._layout(lines)]), {})


class ThePageRowSaysHowTheNumberWasProven(unittest.TestCase):
    """extract_vector_page with the title block drawn: text gives no number."""

    LAYOUT = {
        "page_number": 14, "width": 2592, "height": 1728, "tables": [],
        "blocks": [
            {"bbox": [100, 100, 900, 400], "lines": ["GENERAL NOTES:", "1. ALL WALLS ARE TYPE 4."],
             "text": "GENERAL NOTES:\n1. ALL WALLS ARE TYPE 4."},
            {"bbox": [2450, 1500, 2580, 1600], "lines": ["PROPOSED 1ST", "FLOOR PLAN"],
             "text": "PROPOSED 1ST\nFLOOR PLAN"},
        ],
    }
    LAYOUT["text"] = "\n".join(b["text"] for b in LAYOUT["blocks"])

    def _run(self, answer, **kw):
        async def vlm(image_b64, prompt, max_tokens):
            return (json.dumps(answer), "stop")
        return asyncio.run(pe.extract_vector_page(
            image_b64="x", layout=self.LAYOUT, vlm_call=vlm, **kw))

    def test_today_an_outlined_page_has_no_number(self):
        out = self._run({"sheet_number": "A-101.00", "sheet_title": "PROPOSED 1ST FLOOR PLAN"})
        self.assertIsNone(out["fields"]["sheet_number"])
        self.assertIn("sheet_number_unresolved", out["flags"]["title_block"])
        self.assertNotIn("sheet_number_proof", out["fields"])

    def test_the_models_answer_and_the_ocr_agree(self):
        out = self._run({"sheet_number": "A-101.00", "sheet_title": "PROPOSED 1ST FLOOR PLAN"},
                        outlined=_read())
        f = out["fields"]
        self.assertEqual(f["sheet_number"], "A-101.00")
        self.assertEqual(f["sheet_number_proof"]["how"], ["ocr_equals_model_title_answer"])
        self.assertIn("sheet_number_from_outlined_title_block", out["flags"]["title_block"])
        self.assertNotIn("sheet_number_unresolved", out["flags"]["title_block"])

    def test_the_model_and_the_ocr_disagree_so_the_page_stays_unnumbered(self):
        out = self._run({"sheet_number": "A-102.00", "sheet_title": "PROPOSED 1ST FLOOR PLAN"},
                        outlined=_read())
        self.assertIsNone(out["fields"]["sheet_number"])
        self.assertIn("outlined:disagrees_with_model_title_answer", out["flags"]["title_block"])
        self.assertIn("sheet_number_unresolved", out["flags"]["title_block"])

    def test_a_page_with_a_number_in_its_text_ignores_the_ocr_entirely(self):
        layout = json.loads(json.dumps(self.LAYOUT))
        layout["blocks"].append({"bbox": [2450, 1650, 2580, 1700], "lines": ["A-205.00 3 OF 9"],
                                 "text": "A-205.00 3 OF 9"})
        layout["text"] += "\nA-205.00 3 OF 9"

        async def vlm(image_b64, prompt, max_tokens):
            return (json.dumps({"sheet_number": "A-205.00"}), "stop")
        out = asyncio.run(pe.extract_vector_page(
            image_b64="x", layout=layout, vlm_call=vlm,
            outlined=_read(number="A-999.00", claimed_by_other=False)))
        self.assertEqual(out["fields"]["sheet_number"], "A-205.00")
        self.assertNotIn("sheet_number_proof", out["fields"])


class AFilesClaimsAreSettledBeforeAnyPageIsIndexed(unittest.TestCase):

    def test_two_pages_reading_one_number_both_lose_it(self):
        ctx = {"texts": ["x" * 300] * 4,
               "title_texts": ["S-101.00 1 OF 4", "", "", "S-104.00 4 OF 4"],
               "drawing_index": {}}
        reads = {2: {"number": "S-102.00", "text": "A"}, 3: {"number": "S-102.00", "text": "B"}}
        orig = pos.read_page
        pos.read_page = lambda path, p, dpi=pos.STRIP_DPI: dict(reads[p])
        try:
            got = pos.read_file("f.pdf", ctx)
        finally:
            pos.read_page = orig
        self.assertEqual(sorted(got), [2, 3], "pages 1 and 4 have numbers in their text: never read")
        self.assertTrue(got[2]["claimed_by_other"] and got[3]["claimed_by_other"])

    def test_a_number_another_page_carries_from_its_text_is_not_given_again(self):
        ctx = {"texts": ["x" * 300] * 3,
               "title_texts": ["S-101.00 1 OF 3", "", "S-103.00 3 OF 3"], "drawing_index": {}}
        orig = pos.read_page
        pos.read_page = lambda path, p, dpi=pos.STRIP_DPI: {"number": "S-101.00", "text": ""}
        try:
            got = pos.read_file("f.pdf", ctx)
        finally:
            pos.read_page = orig
        self.assertTrue(got[2]["claimed_by_other"])

    def test_a_number_that_fits_between_its_neighbours_is_marked_as_a_gap(self):
        ctx = {"texts": ["x" * 300] * 3,
               "title_texts": ["S-101.00 1 OF 3", "", "S-103.00 3 OF 3"], "drawing_index": {}}
        orig = pos.read_page
        pos.read_page = lambda path, p, dpi=pos.STRIP_DPI: {"number": "S-102.00", "text": ""}
        try:
            got = pos.read_file("f.pdf", ctx)
        finally:
            pos.read_page = orig
        self.assertTrue(got[2]["gap"])
        self.assertFalse(got[2]["claimed_by_other"])

    def test_a_page_with_almost_no_text_goes_down_the_scan_path_and_is_not_read(self):
        ctx = {"texts": ["x" * 20], "title_texts": [""], "drawing_index": {}}
        self.assertEqual(pos.read_file("f.pdf", ctx), {})


class AnOffsetPageBoxMovesTheTitleStrip(unittest.TestCase):
    """AR.pdf's mediabox starts at (-1296, 864): every char is that far from the
    origin, so its title block sat 'below the page' in no edge strip."""

    def _layout(self, origin):
        ox, oy = origin or (0, 0)
        blocks = [
            {"bbox": [100 + ox, 400 + oy, 900 + ox, 700 + oy], "lines": ["NOTES", "SEE A-301.00"],
             "text": "NOTES\nSEE A-301.00"},
            {"bbox": [2450 + ox, 1500 + oy, 2580 + ox, 1560 + oy],
             "lines": ["DRAWING NAME:", "PROPOSED 1ST FLOOR PLAN SHEET"],
             "text": "DRAWING NAME:\nPROPOSED 1ST FLOOR PLAN SHEET"},
            {"bbox": [2450 + ox, 1600 + oy, 2580 + ox, 1640 + oy], "lines": ["A-101.00"],
             "text": "A-101.00"},
        ]
        L = {"width": 2592.0, "height": 1728.0, "blocks": blocks}
        if origin:
            L["origin"] = list(origin)
        return L

    def test_with_the_origin_it_is(self):
        from lib import plan_text as pt
        t = pt.title_region(self._layout((-1296.0, 864.0)))
        self.assertIn("A-101.00", t)
        self.assertNotIn("A-301.00", t)

    def test_a_page_at_the_origin_reads_as_before(self):
        from lib import plan_text as pt
        self.assertIn("A-101.00", pt.title_region(self._layout(None)))

    def test_strict_never_takes_the_first_of_two_ids(self):
        from lib import plan_text as pt
        ids = ["A-301.00", "A-101.00"]
        self.assertEqual(pt.validate_sheet_number(None, ids, [])[0], "A-301.00")      # today
        self.assertEqual(pt.validate_sheet_number_checked(None, ids, [], strict=True)[0], None)
        self.assertEqual(pt.validate_sheet_number_checked("A-101.00", ids, [], strict=True)[0],
                         "A-101.00")

    def test_strict_refuses_when_the_model_names_another_id(self):
        from lib import plan_text as pt
        self.assertEqual(pt.validate_sheet_number_checked("A-102.00", ["A-101.00"], [], strict=True)[0],
                         None)
        self.assertEqual(pt.validate_sheet_number_checked("2", ["A-101.00"], [], strict=True)[0],
                         "A-101.00")

    def test_strict_off_is_the_old_function(self):
        from lib import plan_text as pt
        self.assertEqual(pt.validate_sheet_number_checked("A-102.00", ["A-101.00"], []),
                         pt.validate_sheet_number("A-102.00", ["A-101.00"], []))


if __name__ == "__main__":
    unittest.main()
