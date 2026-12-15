"""LEGION'S OCR TAG LANE: a tag symbol drawn as a PICTURE is read, or UNREAD.

109 Legion's sheets are 150-dpi pictures: the window tags (a hexagon "W3"), the
door tags (a rounded box "D 40") and the schedule's type bubbles are pixels, so
lib.plan_tag_symbols (a word inside a vector outline) finds none. Operator
ruling 2026-12-14: a PROVEN tag-symbol count is confirmed ("count confirmed;
placement not proven"); a label that is not read is counted as no type.

The picture here is drawn with PIL (real hexagons, real contours found by
cv2); only the OCR engine is a fake, keyed on the ink in the symbol.

Rules: only an outline with no PDF text inside is read; a label is read only
when two enlargements agree, confidently, as exactly one schedule mark with no
look-alike mark, in the schedule's shape; anything else is UNREAD (or `other`
when it is read but is no mark); read tags are counted with count_basis
tag_symbol_ocr, count_confirmed, placement refused; a page whose tags are all
text never reaches the engine.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib import plan_openings as O  # noqa: E402
from lib import plan_tag_ocr as P  # noqa: E402
from tests.test_a_schedule_mark_is_proven_on_the_plans import FakePage  # noqa: E402

S = 150 / 72.0


class PicturePage(FakePage):
    """A page that is a picture: tags drawn as outlines whose label is `ink`
    dark pixels (the fake engine reads the label from the ink count)."""

    def __init__(self):
        super().__init__(width=600.0, height=200.0)
        from PIL import Image, ImageDraw
        self.img = Image.new("RGB", (int(600 * S), int(200 * S)), (255, 255, 255))
        self.d = ImageDraw.Draw(self.img)
        self.renders = 0
        self.is_picture = True

    def pic_tag(self, cx, cy, ink, shape="hexagon"):
        w, h = 18.0 * S, 8.2 * S
        x, y = cx * S, cy * S
        if shape == "hexagon":
            pts = [(x - w / 2, y), (x - w / 4, y - h / 2), (x + w / 4, y - h / 2), (x + w / 2, y),
                   (x + w / 4, y + h / 2), (x - w / 4, y + h / 2)]
            self.d.polygon(pts, outline=(0, 0, 0), fill=(255, 255, 255))
        else:
            self.d.rounded_rectangle((x - w / 2, y - h / 2, x + w / 2, y + h / 2), radius=h / 2 - 0.5,
                                     outline=(0, 0, 0), fill=(255, 255, 255))
        # the label: a block of `ink` dark pixels
        self.d.rectangle((x - ink // 6, y - 1, x - ink // 6 + ink // 3 - 1, y + 1), fill=(0, 0, 0))
        return self

    def render(self, clip, dpi):
        self.renders += 1
        x0, y0, x1, y1 = (int(round(v * S)) for v in clip)
        return self.img.crop((x0, y0, x1, y1))


def fake_read(says):
    """_read_gray stand-in: ink count -> the settle() of canned two reads."""
    def f(eng, gray):
        ink = int((gray < 140).sum())
        reads = says.get(ink)
        if reads is None:
            return P._settle([("", 0.0, 0)] * 9)
        return P._settle(reads)
    return f


def run(page, says, skip=()):
    eng = object()
    with mock.patch("lib.plan_ocr._load", return_value=eng), \
            mock.patch.object(P, "_read_gray", fake_read(says)):
        return P.read_page_tags(page, skip)


class SettleNeedsAgreeingRenderings(unittest.TestCase):
    def test_agree_and_confident(self):
        r = P._settle([("W3", 0.9, 1)] * 6 + [("EM", 0.9, 1)] * 2)
        self.assertEqual(r["text"], "W3")

    def test_a_letter_o_after_a_digit_is_a_zero(self):
        self.assertEqual(P._settle([("D4O", 0.9, 1)] * 4 + [("D40", 0.9, 1)] * 4)["text"], "D40")
        self.assertEqual(P._digit_slots("OO1"), "OO1")        # nothing before a first digit is changed

    def test_renderings_that_argue_are_unread(self):
        r = P._settle([("W3", 0.9, 1)] * 4 + [("EM", 0.97, 1)] * 4)
        self.assertIsNone(r["text"])
        self.assertIn("disagree", r["why"])

    def test_too_few_renderings_agree(self):
        r = P._settle([("W3", 0.9, 1)] * 2 + [("", 0.0, 0)] * 6)
        self.assertIsNone(r["text"])
        self.assertIn("4 renderings", r["why"])

    def test_low_confidence_votes_do_not_count(self):
        r = P._settle([("W3", 0.5, 1)] * 9)
        self.assertIsNone(r["text"])
        self.assertIn("confidence", r["why"])

    def test_nothing(self):
        self.assertEqual(P._settle([("", 0.0, 0)] * 9)["why"], "no label read")


class AReadMustBeAScheduleMark(unittest.TestCase):
    marks = ["W3", "W7", "D40", "S30", "S34"]
    shapes = {"W3": "hexagon", "D40": "rect"}

    def test_exact_mark_any_spacing_in_its_shape(self):
        self.assertEqual(P.match_mark("D 40", self.marks, shapes=self.shapes, shape="rect"), ("D40", None))

    def test_not_a_mark_is_not_guessed_into_one(self):
        m, why = P.match_mark("W5", self.marks)
        self.assertIsNone(m)
        self.assertIn("not a mark", why)

    def test_a_look_alike_mark_makes_it_ambiguous(self):
        m, why = P.match_mark("W3", ["W3", "W8"])
        self.assertIsNone(m)
        self.assertIn("confuses", why)

    def test_wrong_shape(self):
        m, why = P.match_mark("W3", self.marks, shapes=self.shapes, shape="rect")
        self.assertIsNone(m)
        self.assertIn("rect", why)


class TagsAreFoundInThePicture(unittest.TestCase):
    def test_a_hexagon_and_a_rounded_box_are_found_with_their_shapes(self):
        pg = PicturePage().pic_tag(100, 50, 30).pic_tag(300, 50, 36, "rect")
        rows = run(pg, {30: [("W3", 0.9, 1)] * 9, 36: [("D 40", 0.9, 1)] * 9})
        self.assertEqual([(round(r["x"]), round(r["y"]), r["shape"], r["text"]) for r in rows],
                         [(100, 50, "hexagon", "W3"), (300, 50, "rect", "D40")])

    def test_an_outline_with_no_ink_is_not_a_label(self):
        pg = PicturePage().pic_tag(100, 50, 3)
        self.assertEqual(run(pg, {}), [])

    def test_a_tag_whose_label_is_text_in_the_pdf_is_skipped(self):
        pg = PicturePage().pic_tag(100, 50, 30)
        self.assertEqual(run(pg, {30: [("W3", 0.9, 1)] * 9}, skip=[(90, 45, 110, 55)]), [])

    def test_a_square_box_is_not_a_tag(self):
        pg = PicturePage()
        pg.d.rectangle((100 * S, 40 * S, 120 * S, 60 * S), outline=(0, 0, 0))
        pg.d.rectangle((105 * S, 48 * S, 106 * S + 12, 50 * S), fill=(0, 0, 0))
        self.assertEqual(run(pg, {}), [])


class TheCountUsesOnlyReadSymbols(unittest.TestCase):
    def fams(self):
        return {"WINDOW SCHEDULE": {"tags": ["W3", "W7"], "kind": "window", "sheet": "A-402.00",
                                    "form": "panels_ocr", "proof": True}}

    def page(self):
        pg = PicturePage()
        for i, ink in enumerate((24, 27, 30, 33, 36)):
            pg.pic_tag(60 + 100 * i, 50, ink)
        return pg

    says = {24: [("W3", 0.95, 1)] * 9, 27: [("W3", 0.9, 1)] * 9, 30: [("W7", 0.9, 1)] * 9,
            33: [("MD1", 0.95, 1)] * 9, 36: [("W7", 0.9, 1)] * 4 + [("W2", 0.9, 1)] * 4}

    def prove(self, pg, fams):
        with mock.patch("lib.plan_ocr._load", return_value=object()), \
                mock.patch.object(P, "_read_gray", fake_read(self.says)):
            return O.prove_marks(fams, [pg])

    def test_marks_are_proven_and_unread_and_other_are_split(self):
        pg, f = self.page(), self.fams()
        health = self.prove(pg, f)
        self.assertEqual(f["WINDOW SCHEDULE"]["tags"], ["W3", "W7"])
        self.assertEqual(f["WINDOW SCHEDULE"]["shapes"], {"W3": "pictured", "W7": "pictured"})
        self.assertEqual([h["kind"] for h in health], ["tag_labels_read_by_ocr"])
        self.assertIn("3 tag label(s)", health[0]["detail"])
        self.assertIn("1 tag outline(s) were left UNREAD", health[0]["detail"])

    def test_rows_by_type_confirmed_placement_refused(self):
        pg, f = self.page(), self.fams()
        self.prove(pg, f)
        got = O.floor_records(pg, f, None, "refused: test")
        recs = got["records"]["WINDOW SCHEDULE"]
        self.assertEqual(sorted(r["tag"] for r in recs), ["W3", "W3", "W7"])
        for r in recs:
            self.assertTrue(r["count_confirmed"])
            self.assertEqual(r["count_basis"], "tag_symbol_ocr")
            self.assertEqual(r["placement"], "refused")
            self.assertIn("count confirmed; placement not proven", r["how"])
        self.assertEqual((got["ocr_read"], len(got["ocr_unread"])), (3, 1))

    def test_an_unproven_mark_is_refused_by_name(self):
        pg = self.page()
        f = {"WINDOW SCHEDULE": {"tags": ["W3", "W9"], "kind": "window", "sheet": "A-402.00",
                                 "form": "panels_ocr", "proof": True}}
        self.prove(pg, f)
        self.assertEqual(f["WINDOW SCHEDULE"]["tags"], ["W3"])
        self.assertEqual([u[0] for u in f["WINDOW SCHEDULE"]["unproven"]], ["W9"])

    def test_a_page_with_no_such_tag_never_reaches_the_engine(self):
        pg = PicturePage()
        f = self.fams()
        with mock.patch("lib.plan_ocr._load", return_value=object()) as load, \
                mock.patch.object(P, "_read_gray") as rg:
            O.prove_marks(f, [pg])
        rg.assert_not_called()
        self.assertEqual(f["WINDOW SCHEDULE"]["tags"], [])

    def test_the_flag_off_restores_the_text_layer_only_reading(self):
        pg, f = self.page(), self.fams()
        with mock.patch.object(O, "TAG_OCR_ENABLED", False):
            self.prove(pg, f)
        self.assertEqual((f["WINDOW SCHEDULE"]["tags"], pg.renders), ([], 0))


class WhatIsNotATagIsNotUnread(unittest.TestCase):
    def test_hatching_and_dimensions_are_blank_not_unread_and_the_floor_says_minimums(self):
        pg = PicturePage()
        for i, ink in enumerate((24, 27, 30)):
            pg.pic_tag(60 + 100 * i, 50, ink)
        says = {24: [("W3", 0.9, 1)] * 9,                              # a tag
                27: [("2'-7\"", 0.9, 1)] * 9,                           # a dimension: not a mark's form
                30: [("S17", 0.9, 1)] * 9}                             # a door tag the schedule lacks
        f = {"WINDOW SCHEDULE": {"tags": ["W3"], "kind": "window", "sheet": "A-402.00",
                                 "form": "panels_ocr", "proof": True}}
        with mock.patch("lib.plan_ocr._load", return_value=object()), \
                mock.patch.object(P, "_read_gray", fake_read(says)):
            O.prove_marks(f, [pg])
            got = O.floor_records(pg, f, None, "refused: test")
        self.assertEqual((got["ocr_read"], got["ocr_unread"]), (1, []))
        self.assertEqual(got["ocr_other"], ["S17"])


class OnlyAPictureIsRead(unittest.TestCase):
    def test_a_vector_page_is_never_rendered_for_tags(self):
        pg = PicturePage().pic_tag(100, 50, 30)
        pg.is_picture = False
        self.assertEqual(run(pg, {30: [("W3", 0.9, 1)] * 9}), [])
        self.assertEqual(pg.renders, 0)
        self.assertIn("not a picture", P.read_schedule_bubbles(pg, [("WINDOWS", 20.0, 10.0, 28.0, 60.0, "btt"),
                                                                      ("SCHEDULE", 20.0, 62.0, 28.0, 120.0, "btt")])["why_not"])

    def test_a_page_covered_by_images_is_a_picture(self):
        class Obj:
            def __init__(self, b): self.b = b
            def get_bounds(self): return self.b
        class Pdfium:
            def get_objects(self, filter=None, max_depth=15): return [Obj((0, 0, 600, 150))]
        pg = FakePage(width=600.0, height=200.0)
        pg._pg = Pdfium()
        self.assertTrue(P.page_is_picture(pg))
        pg.width = 2000.0
        self.assertFalse(P.page_is_picture(pg))


class ScheduleBubbles(unittest.TestCase):
    def test_a_bubble_is_read_and_takes_its_kind_from_the_title_beside_it(self):
        from PIL import Image, ImageDraw
        pg = PicturePage()
        S_ = S
        pg.d.ellipse((200 * S_, 40 * S_, 217 * S_, 57 * S_), fill=(0, 0, 0))
        pg.d.rectangle((205 * S_, 46 * S_, 205 * S_ + 8, 50 * S_), fill=(255, 255, 255))
        boxes = [("WINDOWS", 20.0, 10.0, 28.0, 60.0, "btt"), ("SCHEDULE", 20.0, 62.0, 28.0, 120.0, "btt")]
        with mock.patch("lib.plan_ocr._load", return_value=object()), \
                mock.patch.object(P, "_read_gray", lambda e, g: P._settle([("W 7", 0.9, 1)] * 9)):
            got = P.read_schedule_bubbles(pg, boxes)
        self.assertEqual((got["marks"], got["kinds"]), (["W7"], {"W7": "window"}))

    def test_no_title_means_no_marks(self):
        got = P.read_schedule_bubbles(PicturePage(), [])
        self.assertEqual(got["marks"], [])
        self.assertIn("title", got["why_not"])


if __name__ == "__main__":
    unittest.main()
