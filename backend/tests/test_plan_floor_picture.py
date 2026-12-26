"""The floor plan printed under a 3D floor (lib/plan_floor_picture.py): placed only when the sheet is proven to line up, cut to
exactly the patch asked for, and cleaned of small writing. Every page here is drawn by the test; no real drawing is used."""
import io
import os
import sys
import unittest
from collections import OrderedDict
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from lib import plan_floor_picture as F  # noqa: E402

DPI = 250
K = DPI / 72.0


def page(draw=None, size=(700, 500), fmt="JPEG", **kw):
    im = Image.new("L", (round(size[0] * K), round(size[1] * K)), 255)
    if draw:
        draw(ImageDraw.Draw(im))
    b = io.BytesIO()
    im.save(b, format=fmt, **({"quality": 90} if fmt == "JPEG" else {}), **kw)
    return b.getvalue()


def letter(d, x, y, w=6, h=10):
    """An E: ink on the left, the top and the bottom, open on the right, as letters are. (A filled box is a drawn thing.)"""
    rect(d, x, y, x + 1.5, y + h)
    for at in (0, h / 2 - 0.7, h - 1.5):
        rect(d, x, y + at, x + w, y + at + 1.5)


def shade(webp):
    return np.asarray(Image.open(io.BytesIO(webp)).convert("L"))


def rect(d, x0, y0, x1, y1):
    d.rectangle([x0 * K, y0 * K, x1 * K, y1 * K], fill=0)


def model(regs, elements=None):
    return {"origin_pt": {"x": 100.0, "y": 400.0, "pt_per_ft": 10.0}, "outline_ft": {"x0": 0.0, "x1": 40.0, "z0": -30.0, "z1": 0.0},
            "elements": elements or [{"level": "FLOOR_1", "sheet": "A-1", "kind": "wall"}, {"level": "FLOOR_2", "sheet": "A-2", "kind": "wall"}],
            "registrations": regs}


def reg(sheet, page_id, dx=0.0, dy=0.0, usable=True):
    return {"sheet_number": sheet, "page_id": page_id, "dx": dx, "dy": dy, "usable": usable, "created_at": "t"}


class Placement(unittest.TestCase):
    def test_a_floor_is_placed_by_its_own_shift(self):
        got = {p["level"]: p for p in F.placements(model([reg("A-1", "p1"), reg("A-2", "p2", 5.0, -7.0)]))}
        m = F.MARGIN_FT
        self.assertEqual(got["FLOOR_1"]["core_ft"], {"x0": -m, "z0": -30 - m, "x1": 40 + m, "z1": m})
        self.assertEqual(got["FLOOR_1"]["core_pt"], (100 - 10 * m, 100 - 10 * m, 500 + 10 * m, 400 + 10 * m))
        self.assertEqual(got["FLOOR_2"]["box_ft"], got["FLOOR_1"]["box_ft"])          # one board size for the whole stack
        self.assertEqual(got["FLOOR_2"]["box_pt"][0] - got["FLOOR_1"]["box_pt"][0], 5.0)
        self.assertEqual(got["FLOOR_2"]["box_pt"][1] - got["FLOOR_1"]["box_pt"][1], -7.0)

    def test_a_sheet_not_proven_to_line_up_gets_no_picture(self):
        for bad in (reg("A-2", "p2", usable=False), reg("A-2", "p2", dx=None), reg("A-2", None)):
            self.assertEqual([p["level"] for p in F.placements(model([reg("A-1", "p1"), bad]))], ["FLOOR_1"], bad)
        # one sheet number on two pages: nobody can say which of them this floor is
        self.assertEqual([p["level"] for p in F.placements(model([reg("A-1", "p1"), reg("A-2", "p2"), reg("A-2", "p9")]))], ["FLOOR_1"])
        self.assertEqual(F.placements({}), [])

    def test_the_address_changes_when_the_picture_would(self):
        solid = {"solids": {"FLOOR_1": [[0, -10, 0.5, 0]]}}
        a = F.placements(dict(model([reg("A-1", "p1")]), **solid))[0]
        b = F.placements(dict(model([reg("A-1", "p1", 1.0)]), **solid))[0]
        c = F.placements(dict(model([reg("A-1", "p1")]), solids={"FLOOR_1": [[1, -10, 1.5, 0]]}))[0]
        self.assertNotEqual(F.address("p", a), F.address("p", b))
        self.assertNotEqual(F.address("p", a), F.address("p", c))         # other walls: the look has to be taken again
        self.assertEqual(F.address("p", a), F.address("p", dict(a)))
        again = F.placements(dict(model([dict(reg("A-1", "p1"), created_at="later")]), **solid))[0]
        self.assertEqual(F.address("p", a), F.address("p", again))        # a new reading of the same thing keeps the picture
        self.assertEqual(F.clean_name(F.address("p", a).split("?v=")[1]), F.digest(a))

    def test_one_drawing_of_several_floors_is_one_picture(self):
        els = [{"level": lv, "sheet": "A-5", "kind": "wall"} for lv in ("FLOOR_5", "FLOOR_6")]
        got = F.placements(dict(model([reg("A-5", "p5")], els), solids={"FLOOR_5": [[0, -9, 1, 0]], "FLOOR_6": [[3, -9, 4, 0]]}))
        self.assertEqual(len(got), 2)
        self.assertEqual(len({F.address("p", g) for g in got}), 1)
        self.assertEqual(got[0]["solids"], [(0, -9, 1, 0), (3, -9, 4, 0)])

    def test_a_name_that_is_not_one_is_refused(self):
        for bad in (None, "", "x", "../../secrets.webp", "0" * 15, "G" * 16, "0" * 17):
            self.assertIsNone(F.clean_name(bad), bad)


class ThePlanGoesOnPastWhatWasRead(unittest.TestCase):
    """The parts read reach only as far as they were read: the plan drawn on the sheet can go on past them, and all of it must show."""

    def strong(self, **kw):
        return dict(model([reg("A-1", "p1")], [{"level": "FLOOR_1", "sheet": "A-1", "kind": "shear wall"}]), **kw)

    def test_the_patch_is_wide_and_says_where_the_known_part_is(self):
        (p,) = F.placements(self.strong())
        m = F.MARGIN_FT
        self.assertEqual(p["core_pt"], (100 - 10 * m, 100 - 10 * m, 500 + 10 * m, 400 + 10 * m))
        self.assertLess(p["box_ft"]["x0"], -20)
        self.assertGreater(p["box_ft"]["x1"], 60)
        self.assertEqual(p["ppf"], 10.0)

    def test_a_room_wall_read_somewhere_does_not_cut_the_plan_back_to_what_was_read(self):
        """How far a plan goes is on its own drawing. One wall read (or all of them, or a wall of another floor) says nothing of it."""
        two = [reg("A-1", "p1"), reg("A-2", "p2")]
        strong = [{"level": lv, "sheet": sh, "kind": "shear wall"} for lv, sh in (("FLOOR_1", "A-1"), ("FLOOR_2", "A-2"))]
        want = [(p["level"], p["box_ft"], p["core_ft"]) for p in F.placements(model(two, strong))]
        self.assertEqual(len(want), 2)
        for walls in ([("FLOOR_2", "A-2")], [("FLOOR_1", "A-1")], [("FLOOR_1", "A-1")] * 40 + [("FLOOR_2", "A-2")] * 40):
            els = strong + [{"level": lv, "sheet": sh, "kind": "wall"} for lv, sh in walls]
            self.assertEqual([(p["level"], p["box_ft"], p["core_ft"]) for p in F.placements(model(two, els))], want, len(walls))

    def test_the_viewer_is_told_the_known_part_so_the_ground_stands_still(self):
        from lib import plan_model3d as M
        (row,) = M.floor_plans(self.strong(), "p")
        m = F.MARGIN_FT
        self.assertIs(row["searched"], True)
        self.assertEqual(row["known_ft"], {"x0": -m, "z0": -30 - m, "x1": 40 + m, "z1": m})

    def drawn(self, d):
        """Twelve points a foot. The known part is 240..480; the plan runs on to 100 on the left, with a room across a hall; a detail and a title stand apart."""
        for y in (100, 300):
            rect(d, 100, y, 480, y + 1)
            rect(d, 100, y + 7, 480, y + 8)                  # the two faces of a long wall
        for x in (100, 240, 473):
            rect(d, x, 100, x + 1, 308)
            rect(d, x + 7, 100, x + 8, 308)
        rect(d, 20, 20, 21, 380)                             # a lone line: the lot's edge
        rect(d, 486, 120, 600, 290)                          # the filled house next door, right against its wall
        for x in (620, 640):
            rect(d, x, 150, x + 1, 250)
            rect(d, x + 7, 150, x + 8, 250)                  # another drawing, away from this one

    def test_a_table_printed_close_beside_the_plan_is_not_followed(self):
        """Its black title bar is as thick as a wall and reaches the empty margin round what was read, but it touches nothing that was read."""
        def d_(d):
            self.drawn(d)
            rect(d, 502, 180, 690, 200)                      # the bar: 20 inches high, 14 points past the plan's right wall
            for y in range(215, 330, 15):
                rect(d, 502, y, 690, y + 1)                  # and the table's lines under it
        box, core = (0, 0, 700, 400), (222, 82, 499, 326)     # what was read is 240..481 across: the core is 18 points wider all round
        a = shade(F.picture(page(d_), DPI, box, core_pt=core, ppf=12.0))
        k = a.shape[1] / 700
        self.assertGreater(a[round(178 * k):round(335 * k), round(504 * k):round(695 * k)].min(), 230)
        self.assertGreater((a[:, round(98 * k):round(110 * k)] < 120).sum(), 200)          # the plan's own far wall still is

    def test_a_pair_of_lines_that_runs_off_and_closes_nothing_is_not_followed(self):
        """A pipe in the street or a lot line and a curb: two lines as far apart as a wall's faces, along the house and on past it. A wall that
        runs on past what was read has a wall across it somewhere; a short one (a rail) is let be."""
        def d_(end):
            def d(p):
                self.drawn(p)
                for y in (84, 93):
                    rect(p, 100, y, 690 if end != "short" else 560, y + 1)
                if end == "closed":
                    for x in (640, 648):
                        rect(p, x, 84, x + 1, 390)
            return d
        for end, shown in (("open", False), ("closed", True), ("short", True)):
            a = shade(F.picture(page(d_(end)), DPI, (0, 0, 700, 400), core_pt=(240, 80, 485, 315), ppf=12.0))
            k = a.shape[1] / 700
            self.assertEqual((a[round(82 * k):round(96 * k), round(505 * k):round(555 * k)] < 160).sum() > 20, shown, end)
            self.assertGreater((a[:, round(98 * k):round(110 * k)] < 120).sum(), 200, end)

    def test_the_whole_plan_is_found_and_what_is_not_the_plan_is_left_out(self):
        box, core = (0, 0, 700, 400), (240, 95, 485, 315)
        a = shade(F.picture(page(self.drawn), DPI, box, core_pt=core, ppf=12.0))
        k = a.shape[1] / 700
        self.assertGreater((a[:, round(98 * k):round(110 * k)] < 120).sum(), 200)          # its far wall is there
        self.assertEqual((a[:, :round(70 * k)] < 200).sum(), 0)
        self.assertEqual((a[:, round(560 * k):] < 200).sum(), 0)
        dark = np.where((a < 120).any(axis=0))[0]
        self.assertAlmostEqual(dark[0] / k, 100, delta=1.5)            # and it stands where it stood
        self.assertLess(dark[-1] / k, 481 + 1.7 * 12)                   # of the house next door only what lies within the margin

    def test_a_side_reached_only_across_doorways_is_part_of_the_plan(self):
        """A shop front: the far wall stands apart from the rest, with a double door at each corner. Nothing that was read touches it; the
        long walls stop at the doors, and on the other side of each door a piece of wall goes on in the same line."""
        def d_(d):
            for y in (100, 300):
                for x0, x1 in ((240, 480), (560, 620)):
                    rect(d, x0, y, x1, y + 1)
                    rect(d, x0, y + 7, x1, y + 8)
            for x in (240, 612):
                rect(d, x, 100, x + 1, 308)
                rect(d, x + 7, 100, x + 8, 308)
        a = shade(F.picture(page(d_), DPI, (0, 0, 700, 400), core_pt=(222, 82, 430, 326), ppf=12.0))
        k = a.shape[1] / 700
        self.assertGreater((a[round(120 * k):round(290 * k), round(610 * k):round(622 * k)] < 120).sum(), 200)

    def test_a_far_wall_joined_by_glass_alone_is_part_of_the_plan(self):
        """The back wall runs on to the far corner, past a cross wall; the far wall itself stands between two glass fronts, in line with nothing that was read."""
        def d_(d):
            for y, x1 in ((100, 620), (300, 480)):
                rect(d, 240, y, x1, y + 1)
                rect(d, 240, y + 7, x1, y + 8)
            for x, y0, y1 in ((240, 100, 308), (540, 100, 160), (606, 150, 274)):
                rect(d, x, y0, x + 1, y1)
                rect(d, x + 7, y0, x + 8, y1)
            rect(d, 100, 340, 640, 341)                                    # and below it a long wall of some other drawing
            rect(d, 100, 347, 640, 348)
        a = shade(F.picture(page(d_), DPI, (0, 0, 700, 400), core_pt=(222, 82, 430, 306), ppf=12.0))
        k = a.shape[1] / 700
        self.assertGreater((a[round(160 * k):round(265 * k), round(604 * k):round(616 * k)] < 120).sum(), 200)
        self.assertEqual((a[round(338 * k):round(350 * k), round(520 * k):] < 200).sum(), 0)

    def test_the_next_plan_on_the_sheet_is_not_reached_across_the_paper_between(self):
        """Two plans side by side, their long walls in one line and the paper between them no wider than a big door: each is shut by its own end wall."""
        def d_(d):
            for y in (100, 300):
                for x0, x1 in ((120, 340), (430, 640)):
                    rect(d, x0, y, x1, y + 1)
                    rect(d, x0, y + 7, x1, y + 8)
            for x in (120, 332, 430, 632):
                rect(d, x, 100, x + 1, 308)
                rect(d, x + 7, 100, x + 8, 308)
        a = shade(F.picture(page(d_), DPI, (0, 0, 700, 400), core_pt=(102, 82, 358, 326), ppf=12.0))
        k = a.shape[1] / 700
        self.assertEqual((a[:, round(385 * k):] < 200).sum(), 0)
        self.assertGreater((a[:, round(330 * k):round(342 * k)] < 120).sum(), 200)

    def test_the_sheets_title_block_is_no_part_of_the_plan(self):
        def d2(d):
            self.drawn(d)
            for y in (200, 207):
                rect(d, 473, y, 640, y + 1)                                # a balcony's rail runs right up to the title block
            rect(d, 560, 0, 561, 400)                                      # the title block's line, the whole height of the sheet
            for x in (566, 640):
                rect(d, x, 0, x + 1, 400)
        a = shade(F.picture(page(d2), DPI, (0, 0, 700, 400), core_pt=(240, 95, 485, 315), ppf=12.0))
        k = a.shape[1] / 700
        self.assertEqual((a[:, round(558 * k):] < 200).sum(), 0)
        self.assertGreater((a[:, round(500 * k):round(550 * k)] < 200).sum(), 10)

    def test_a_plan_with_nothing_more_to_find_keeps_the_known_part(self):
        a = shade(F.picture(page(lambda d: rect(d, 250, 150, 257, 250)), DPI, (0, 0, 700, 400), core_pt=(240, 95, 485, 315), ppf=12.0))
        self.assertGreater((a < 120).sum(), 50)


class Picture(unittest.TestCase):
    def test_the_patch_is_exactly_the_one_asked_for(self):
        # a thick wall whose left edge is at 200 pt: in a patch from 150 to 350 it starts a quarter of the way across
        a = shade(F.picture(page(lambda d: rect(d, 200, 120, 230, 380)), DPI, (150, 100, 350, 400)))
        dark = np.where((a < 100).mean(axis=0) > 0.5)[0]
        self.assertAlmostEqual(dark[0] / a.shape[1], 0.25, delta=0.006)
        self.assertAlmostEqual(dark[-1] / a.shape[1], 0.40, delta=0.006)
        self.assertAlmostEqual(a.shape[1] / a.shape[0], 200 / 300, delta=0.005)

    def test_past_the_edge_of_the_sheet_is_paper_and_the_shape_holds(self):
        a = shade(F.picture(page(lambda d: rect(d, 0, 0, 40, 300)), DPI, (-100, 0, 100, 300)))
        self.assertAlmostEqual(a.shape[1] / a.shape[0], 200 / 300, delta=0.005)
        self.assertGreater(a[:, :a.shape[1] // 2 - 6].min(), 230)
        self.assertLess(a[:, int(a.shape[1] * 0.55)].mean(), 60)
        self.assertIsNone(F.picture(page(), DPI, (5000, 5000, 5100, 5100)))

    def test_writing_goes_and_the_drawing_stays(self):
        def d_(d):
            rect(d, 100, 100, 104, 300)                                  # a wall
            rect(d, 104, 200, 160, 203)                                  # a wall standing on it, no writing near
            for i in range(6):
                letter(d, 200 + i * 9, 150)              # six letters
            rect(d, 198, 163, 256, 164)                                  # the line under them
            rect(d, 300, 240, 360, 242)                                  # a loose line with no writing over it: a drawn line
        a = shade(F.picture(page(d_), DPI, (50, 50, 450, 350)))
        s = a.shape[1] / 400.0
        box = lambda x0, y0, x1, y1: a[int((y0 - 50) * s):int((y1 - 50) * s), int((x0 - 50) * s):int((x1 - 50) * s)]  # noqa: E731
        self.assertGreater(box(190, 145, 262, 170).min(), 230)
        self.assertLess(box(101, 120, 103, 280).mean(), 60)
        self.assertLess(box(110, 200.5, 155, 202.5).mean(), 90)
        self.assertLess(box(305, 240, 355, 242).mean(), 110)

    def test_a_letter_run_into_a_line_goes_with_its_word_and_the_line_stays(self):
        def d_(d):
            rect(d, 100, 150, 220, 151)                                  # a door's leaf, a line
            for i in range(4):
                letter(d, 120 + i * 9, 154)
            letter(d, 156, 150.5, 6, 13)                                 # the last letter stands on the line
            rect(d, 300, 100, 301, 260)                                  # a wall's line, with a jamb on it and no writing near
            rect(d, 301, 180, 306, 188)
        a = shade(F.picture(page(d_), DPI, (50, 50, 450, 350)))
        s = a.shape[1] / 400.0
        box = lambda x0, y0, x1, y1: a[int((y0 - 50) * s):int((y1 - 50) * s), int((x0 - 50) * s):int((x1 - 50) * s)]  # noqa: E731
        self.assertGreater(box(118, 153, 170, 168).min(), 200)
        self.assertLess(box(105, 149.8, 215, 151.4).min(axis=0).max(), 120)
        self.assertLess(box(302, 181, 305, 187).mean(), 60)

    def test_a_printed_word_goes_whole_even_run_together_and_what_it_crosses_stays(self):
        words = [(100, 100, 130, 110), (200, 150, 230, 160), (300, 200, 330, 212), (369, 107, 391, 118)]

        def d_(d):
            for i in range(5):
                letter(d, 100 + i * 5.5, 100)                            # letters that touch: one mark, wider than any letter
            rect(d, 215, 80, 216, 260)                                   # a wall's line right through a word
            for i in range(5):
                letter(d, 200 + i * 5.5, 150)
            d.line([v * K for v in (290, 190, 345, 225)], fill=0, width=int(2 * K))      # a door's leaf standing open across a word's place
            d.polygon([v * K for v in (380, 100, 392, 112, 380, 124, 368, 112)], outline=0, width=3)     # a tag, its letters over its outline
            letter(d, 369, 108, 8, 9)
            letter(d, 383, 108, 8, 9)
            rect(d, 379, 140, 440, 141.2)
            rect(d, 379, 112, 380.2, 140)                                # a wall's short face, right through the tag
        img = page(d_)
        s, looks = None, []
        for w in ((), words):
            a = shade(F.picture(img, DPI, (50, 50, 450, 350), words=w))
            s = a.shape[1] / 400.0
            looks.append(a)
        box = lambda a, x0, y0, x1, y1: a[int((y0 - 50) * s):int((y1 - 50) * s), int((x0 - 50) * s):int((x1 - 50) * s)]  # noqa: E731
        self.assertLess(box(looks[0], 98, 98, 132, 112).min(), 90)       # without the words' places it stays
        a = looks[1]
        self.assertGreater(box(a, 98, 98, 132, 112).min(), 230)
        self.assertGreater(box(a, 198, 148, 213, 162).min(), 230)
        self.assertLess(box(looks[0], 366, 98, 394, 126).min(), 90)
        self.assertGreater(box(a, 366, 98, 377, 126).min(), 200)
        self.assertGreater(box(a, 383, 98, 394, 126).min(), 200)
        self.assertLess(box(a, 379.2, 116, 380, 138).max(), 160)
        self.assertLess(box(a, 215.2, 85, 215.8, 255).max(), 140)         # the line is whole
        self.assertLess(box(a, 295, 192, 340, 222).min(axis=0).max(), 140)

    def test_the_words_places_travel_with_the_placement_and_change_its_name(self):
        r = [reg("A-1", "p1"), reg("A-2", "p2", dx=5.0)]
        plain_ = F.placements(model(r))
        m = dict(model(r), writing={"p1": F.pack_words([(120.2, 150.7, 140.1, 160.0), (9000, 9000, 9010, 9010)])})
        got = {p["page_id"]: p for p in F.placements(m)}
        self.assertEqual(got["p1"]["words"], [(120, 150, 141, 160)])     # only the words on the patch
        self.assertEqual(got["p2"]["words"], [])
        self.assertNotEqual(F.digest(got["p1"]), F.digest(plain_[0]))
        self.assertEqual(F.digest(got["p2"]), F.digest(plain_[1]))
        self.assertEqual(F.unpack_words("nonsense 1,2 1,2,3,4 a,b,c,d"), [(1, 2, 3, 4)])

    def test_an_emptied_bubble_goes_a_sink_and_a_column_stay(self):
        def d_(d):
            at = lambda *v: [q * K for q in v]  # noqa: E731
            d.polygon(at(100, 112, 112, 100, 124, 112, 112, 124), outline=0, width=3)      # a door tag's diamond
            letter(d, 109, 108, 5, 8)
            d.ellipse(at(150, 100, 176, 126), outline=0, width=3)                          # a window tag's circle
            letter(d, 157, 108, 5, 9)
            letter(d, 165, 108, 5, 9)
            d.ellipse(at(200, 100, 226, 122), outline=0, width=3)                          # a sink and its drain
            d.ellipse(at(212, 110, 214.5, 112.5), outline=0, width=3)
            d.rectangle(at(250, 100, 274, 124), outline=0, width=3)                        # a column drawn as an outline
        a = shade(F.picture(page(d_), DPI, (50, 50, 450, 350)))
        s = a.shape[1] / 400.0
        box = lambda x0, y0, x1, y1: a[int((y0 - 50) * s):int((y1 - 50) * s), int((x0 - 50) * s):int((x1 - 50) * s)]  # noqa: E731
        self.assertGreater(box(98, 98, 180, 128).min(), 200)
        self.assertLess(box(198, 98, 228, 124).min(), 90)
        self.assertLess(box(248, 98, 276, 126).min(), 90)

    def test_the_bands_a_tall_sheet_is_read_in_leave_no_seam(self):
        def d_(d):
            for y in range(20, 1180, 14):
                letter(d, 60, y, 6, 8)                                # writing all the way down
            rect(d, 100, 10, 103, 1190)                                  # one wall all the way down
        a = shade(F.picture(page(d_, size=(200, 1200)), DPI, (0, 0, 200, 1200)))
        s = a.shape[0] / 1200.0
        self.assertGreater(a[:, int(50 * s):int(75 * s)].min(), 230)
        self.assertLess(a[int(20 * s):int(1180 * s), int(101.5 * s)].max(), 90)

    def test_the_pictures_own_dots_per_inch_win(self):
        # rendered at 300 and said so in the file, while the name's rule says 250: placed by what the file says
        im = Image.new("L", (round(700 * 300 / 72), round(500 * 300 / 72)), 255)
        ImageDraw.Draw(im).rectangle([200 * 300 / 72, 100 * 300 / 72, 240 * 300 / 72, 400 * 300 / 72], fill=0)
        b = io.BytesIO()
        im.save(b, format="JPEG", quality=90, dpi=(300, 300))
        a = shade(F.picture(b.getvalue(), 250, (100, 100, 300, 400)))
        dark = np.where((a < 100).mean(axis=0) > 0.5)[0]
        self.assertAlmostEqual(dark[0] / a.shape[1], 0.5, delta=0.01)

    def test_a_big_patch_is_kept_small(self):
        a = shade(F.picture(page(size=(1500, 900)), DPI, (0, 0, 1500, 900)))
        self.assertEqual(max(a.shape), F.MAX_EDGE)


    def test_a_column_standing_on_its_own_is_not_taken_for_a_letter(self):
        def d_(d):
            rect(d, 100, 100, 112, 105)                                  # a small filled column, nothing touching it
            d.rectangle([200 * K, 100 * K, 212 * K, 108 * K], outline=0, width=3)      # one drawn as an outline
            d.ellipse([300 * K, 100 * K, 310 * K, 110 * K], outline=0, width=6)        # the letter O
            for i in range(5):
                d.rectangle([(320 + i * 9) * K, 100 * K, (322 + i * 9) * K, 110 * K], fill=0)      # letters like I and L
                d.rectangle([(320 + i * 9) * K, 108 * K, (326 + i * 9) * K, 110 * K], fill=0)
        a = shade(F.picture(page(d_), DPI, (50, 50, 450, 350)))
        s = a.shape[1] / 400.0
        box = lambda x0, y0, x1, y1: a[int((y0 - 50) * s):int((y1 - 50) * s), int((x0 - 50) * s):int((x1 - 50) * s)]  # noqa: E731
        self.assertLess(box(101, 101, 111, 104).mean(), 60)
        self.assertLess(box(199, 99, 213, 109).mean(), 200)
        self.assertGreater(box(298, 98, 370, 112).min(), 230)

    def test_a_few_greys_only_so_the_file_is_small(self):
        a = shade(F.picture(page(lambda d: rect(d, 100, 100, 130, 300)), DPI, (50, 50, 450, 350)))
        self.assertLessEqual(len(np.unique(a)), F.INKS)


class LooksRight(unittest.TestCase):
    """The parts the model drew are laid over the finished picture: right where they are, or the picture is not shown."""
    BOX = {"x0": 0.0, "z0": -30.0, "x1": 40.0, "z1": 0.0}
    WALLS = [(2, -28, 38, -27.5), (2, -3, 38, -2.5), (2, -28, 2.5, -2.5), (37.5, -28, 38, -2.5), (14, -28, 14.5, -15), (22, -15, 38, -14.5), (26, -14.5, 26.5, -3), (2, -12, 11, -11.5)]

    def pic(self, dx=0.0, dz=0.0, extra=()):
        im = Image.new("L", (1600, 1200), 255)
        d = ImageDraw.Draw(im)
        for x0, z0, x1, z1 in [*self.WALLS, *extra]:
            d.rectangle([(x0 + dx) * 40, (z0 + dz + 30) * 40, (x1 + dx) * 40, (z1 + dz + 30) * 40], outline=0, width=4)
        b = io.BytesIO()
        im.save(b, format="WEBP", lossless=True)
        return b.getvalue()

    def test_in_its_place(self):
        ok, said = F.lines_up(self.pic(), self.BOX, self.WALLS)
        self.assertTrue(ok, said)
        self.assertGreater(said["here"], 0.95)

    def test_a_foot_or_two_off_is_refused_whichever_way(self):
        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -2), (1.5, 1.5), (2, -1)):
            ok, said = F.lines_up(self.pic(dx, dz), self.BOX, self.WALLS)
            self.assertFalse(ok, (dx, dz, said))

    def test_another_floor_s_drawing_is_refused(self):
        other = [(z0 + 32, x0 - 33, z1 + 32, x1 - 33) for x0, z0, x1, z1 in self.WALLS]
        im = Image.new("L", (1600, 1200), 255)
        d = ImageDraw.Draw(im)
        for x0, z0, x1, z1 in other:
            d.rectangle([x0 * 40, (z0 + 30) * 40, x1 * 40, (z1 + 30) * 40], outline=0, width=4)
        b = io.BytesIO()
        im.save(b, format="WEBP", lossless=True)
        self.assertFalse(F.lines_up(b.getvalue(), self.BOX, self.WALLS)[0])

    def test_too_few_parts_to_tell_leaves_it_to_the_stored_alignment(self):
        self.assertTrue(F.lines_up(self.pic(2, 0), self.BOX, self.WALLS[:3])[0])


class Route(unittest.TestCase):
    """GET .../plan-model3d/floor/{page_id}.webp through the app: the project's own pages only, made once, kept by the browser."""

    PID = "64b000000000000000000001"
    #: eight walls in the model's feet, and the same walls in sheet points (10 to a foot, the model's corner at 100, 400)
    STANDS = [list(map(float, w)) for w in LooksRight.WALLS]
    DRAWN = [(100 + x0 * 10, 400 + z0 * 10, 100 + x1 * 10, 400 + z1 * 10) for x0, z0, x1, z1 in LooksRight.WALLS]
    FID = "64b000000000000000000002"

    def _client(self, owner="p1"):
        import server
        self.warmed = []
        from fastapi.testclient import TestClient

        async def user():
            return {"_id": "u1", "id": "u1", "role": "admin", "company_id": "co_a", "account_status": "approved", "full_name": "T", "assigned_projects": []}

        async def yes(*_a, **_k):
            return None

        class Col:
            def __init__(self, rows):
                self.rows = rows

            async def find_one(self, q, *_a, **_k):
                for r in self.rows:
                    if "_id" in q and str(r["_id"]) == str(q["_id"]) and all(str(r.get(k)) == str(v) for k, v in q.items() if k == "project_id"):
                        return dict(r)
                return None

            def find(self, *_a, **_k):
                return self

            async def to_list(self, *_a):
                return [dict(r) for r in self.rows]

            async def count_documents(self, *_a, **_k):
                return len(self.rows)

        class Db:
            def __getitem__(self, _name):            # nothing else is stored: no counts, no answers, no sheet left unread
                return Col([])
            projects = Col([])
            document_page_index = Col([{"_id": self.PID, "file_id": self.FID, "page_number": 1, "file_name": "a.pdf", "file_hash": "h"}])
            project_files = Col([{"_id": self.FID, "project_id": owner, "name": "a.pdf"}])
        kept, fetched = {}, []

        class R2:
            def get_object(self, Bucket, Key):
                return {"Body": io.BytesIO(kept[Key])}

        async def fetch(p):
            fetched.append(p)
            return page(lambda d: [rect(d, *q) for q in self.DRAWN])

        async def inputs(pid):
            return {"pid": pid, "walls": self.STANDS}

        async def same(_pid):
            return "nothing changed"

        async def build(pid):
            inp = await server._model3d_inputs(pid)
            m = dict(model([reg("A-1", self.PID)]), status="ready", glb=b"glb", label="City-filed", refused=[], counts={"wall": 1}, heights_basis="",
                     solids={"FLOOR_1": inp["walls"]})
            return {"filed": m}
        server.app.dependency_overrides[server.get_current_user] = user
        self.addCleanup(server.app.dependency_overrides.clear)
        for name, v in (("db", Db()), ("_assert_project_access", yes), ("_r2_client", R2()), ("R2_BUCKET_NAME", "b"), ("_fetch_page_jpeg", fetch), ("_model3d_inputs", inputs), ("_model3d_build", build),
                        ("_spawn_model3d_warm", lambda pid: self.warmed.append(pid)), ("_model3d_fingerprint", same), ("_MODEL3D_SERVED", {}), ("_MODEL3D_PLANS", {}), ("_MODEL3D_WARMED", {}),
                        ("_upload_to_r2", lambda data, key, ct: kept.__setitem__(key, data))):
            p = patch.object(server, name, v)
            p.start()
            self.addCleanup(p.stop)
        return TestClient(server.app), kept, fetched

    def _named(self, c, project="p1"):
        """The address the summary hands out."""
        return c.get(f"/api/projects/{project}/plan-model3d").json()["tracks"][0]["floor_plans"][0]["url"]

    def test_made_once_then_served_from_the_store(self):
        c, kept, fetched = self._client()
        u = self._named(c)
        a = c.get(u)
        self.assertEqual(a.status_code, 200, a.text)
        self.assertEqual(a.headers["content-type"], "image/webp")
        self.assertIn("immutable", a.headers["cache-control"])
        self.assertIn("private", a.headers["cache-control"])
        self.assertEqual(a.headers["vary"], "Authorization")              # the next account on this computer asks anew
        b = c.get(u)
        self.assertEqual(b.content, a.content)
        self.assertEqual((len(kept), len(fetched)), (1, 1))
        self.assertTrue(next(iter(kept)).startswith(f"plans/p1/{self.FID}/"))

    def _slow(self, hold, asks, store=True, fail=False):
        """Ask for the picture `asks` times on one event loop while it is held back in the making; then let it be made and ask again."""
        import asyncio
        import threading
        import httpx
        import server
        c, kept, fetched = self._client()
        u = self._named(c)
        go = threading.Event()
        self.addCleanup(go.set)
        made = []
        real = F.picture

        def held(*a, **k):
            made.append(1)
            go.wait(20)
            if fail:
                raise ValueError("no")
            return real(*a, **k)

        async def run():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app, raise_app_exceptions=False), base_url="http://t") as h:
                first = await asyncio.gather(*(h.get(u) for _ in range(asks)))
                go.set()
                for _ in range(200):
                    if not server._MODEL3D_MAKING:
                        break
                    await asyncio.sleep(0.02)
                return first, await h.get(u)
        with patch.object(F, "picture", held), patch.object(server, "_MODEL3D_HOLD_S", hold, create=True), \
                patch.object(server, "_MODEL3D_MAKING", {}, create=True), patch.object(server, "_MODEL3D_MADE", OrderedDict(), create=True), \
                patch.object(server, "_MODEL3D_DRAWING", asyncio.Semaphore(1)), \
                patch.object(server, "_r2_client", server._r2_client if store else None):
            first, then = asyncio.run(asyncio.wait_for(run(), 30))
        return first, then, len(made), kept

    def test_a_picture_still_being_made_is_said_to_be_coming(self):
        """A big drawing takes longer to make than a line is held open: the answer is that it is coming, and it is made once however many ask."""
        first, then, made, kept = self._slow(0.2, 3)
        for r in first:
            self.assertEqual(r.status_code, 202, r.text)
            self.assertEqual(r.content, b"")
            self.assertIn("no-store", r.headers["cache-control"])
        self.assertEqual((then.status_code, then.headers["content-type"]), (200, "image/webp"))
        self.assertIn("immutable", then.headers["cache-control"])
        self.assertEqual((made, len(kept)), (1, 1))

    def test_it_is_handed_over_also_where_it_cannot_be_stored(self):
        _first, then, made, kept = self._slow(0.2, 1, store=False)
        self.assertEqual((then.status_code, made), (200, 1))

    def test_one_that_cannot_be_made_is_an_error_not_coming_for_ever(self):
        first, then, _made, _kept = self._slow(0.2, 1, fail=True)
        self.assertEqual((first[0].status_code, then.status_code), (202, 500))

    def test_a_drawing_that_does_not_fit_under_the_parts_is_never_shown(self):
        self.DRAWN = [(x0 + 15, y0, x1 + 15, y1) for x0, y0, x1, y1 in self.DRAWN]        # the sheet sits a foot and a half off
        c, kept, fetched = self._client()
        u = self._named(c)
        for _ in range(2):
            r = c.get(u)
            self.assertEqual(r.status_code, 409)
            self.assertIn("does not line up", r.json()["detail"])
        self.assertEqual(len(fetched), 1)                                 # looked at once, and the answer kept

    def test_the_picture_is_made_off_the_event_loop(self):
        import threading
        loop, where = [], []
        c, _k, _f = self._client()
        real = F.picture

        def seen(*a, **k):
            where.append(threading.current_thread().name)
            return real(*a, **k)
        import server
        fetch = server._fetch_page_jpeg

        async def on_loop(p):
            loop.append(threading.current_thread().name)
            return await fetch(p)
        with patch.object(F, "picture", seen), patch.object(server, "_fetch_page_jpeg", on_loop):
            self.assertEqual(c.get(self._named(c)).status_code, 200)
        self.assertEqual(len(where), 1)
        self.assertNotEqual(where, loop)

    def test_another_projects_page_and_nonsense_are_not_found(self):
        c, _k, fetched = self._client(owner="p2")
        u = self._named(c)
        self.assertEqual(c.get(u).status_code, 404)                                                      # the page is another project's
        self.assertEqual(c.get(f"/api/projects/p2/plan-model3d/floor/{self.PID}.webp?v={'0' * 16}").status_code, 404)      # a name nobody handed out
        self.assertEqual(c.get(f"/api/projects/p2/plan-model3d/floor/{self.PID}.webp").status_code, 404)
        self.assertEqual(c.get("/api/projects/p2/plan-model3d/floor/zzz.webp?v=" + "0" * 16).status_code, 404)
        self.assertEqual(fetched, [])

    def test_the_pictures_are_made_ahead_once_per_model(self):
        import asyncio
        import server
        c, kept, fetched = self._client()
        c.get("/api/projects/p1/plan-model3d")
        self.assertEqual(self.warmed, ["p1"])
        asyncio.run(server._model3d_warm("p1"))
        self.assertEqual((len(kept), len(fetched)), (1, 1))
        asyncio.run(server._model3d_warm("p1"))
        c.get("/api/projects/p1/plan-model3d")
        self.assertEqual((self.warmed, len(fetched)), (["p1"], 1))
        self.assertEqual(c.get(self._named(c)).status_code, 200)
        self.assertEqual(len(fetched), 1)                                 # the first person to look waits for nothing

    def test_a_building_made_while_a_read_failed_is_not_made_again_for_its_pictures(self):
        """Such a building is sent and not kept: the next opening makes it again, the pictures it names do not."""
        import asyncio
        import server
        c, kept, fetched = self._client()
        built, build = [], server._model3d_build

        async def short(pid):
            built.append(1)
            server._could_not_read("something", ConnectionError())
            return await build(pid)
        with patch.object(server, "_model3d_build", short):
            u = self._named(c)
            self.assertEqual(c.get(u).status_code, 200)
            self.assertEqual((len(built), self.warmed, server._MODEL3D_SERVED), (1, [], {}))      # nor are they made ahead of it
            asyncio.run(server._model3d_warm("p1"))
        self.assertEqual(server._MODEL3D_WARMED, {})


if __name__ == "__main__":
    unittest.main()
