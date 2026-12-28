"""A page whose box does not start at (0, 0) (Baily AR.pdf: -1296,-864 .. 1296,864)
has its words (pdfplumber) and its ink (pdfium) a whole sheet apart. PlanPage
puts them in ONE frame when - and only when - the shift is proven."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

WORDS = [(f"ROOM{i}", -250 + 90 * (i % 6), -260 - 60 * (i // 6)) for i in range(12)]


def make_pdf(path, box, rotate=0, words=WORDS):
    """One page, MediaBox = CropBox = box; each word in Helvetica 12 with a box drawn round it."""
    ops = []
    for t, x, y in words:
        ops.append(f"{x - 3} {y - 4} 50 18 re S")
        ops.append(f"BT /F1 12 Tf {x} {y} Td ({t}) Tj ET")
    stream = "\n".join(ops).encode()
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            (f"<< /Type /Page /Parent 2 0 R /MediaBox [{box[0]} {box[1]} {box[2]} {box[3]}] "
             f"/CropBox [{box[0]} {box[1]} {box[2]} {box[3]}] /Rotate {rotate} /Contents 4 0 R "
             f"/Resources << /Font << /F1 5 0 R >> >> >>").encode(),
            b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out = b"%PDF-1.4\n"
    offs = []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    for o in offs:
        out += b"%010d 00000 n \n" % o
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    Path(path).write_bytes(out)


class OneFrameForWordsAndInk(unittest.TestCase):
    def _page(self, box, **kw):
        from lib.plan_page import PlanPage
        d = tempfile.mkdtemp()
        p = Path(d) / "t.pdf"
        make_pdf(p, box, **kw)
        return PlanPage(str(p), 1)

    def test_words_land_on_their_own_ink_when_the_box_is_offset(self):
        pg = self._page((-300, -600, 300, -200))
        got = {t: (x, y) for t, x, y, _d in pg.directed_words}
        self.assertEqual(len(got), 12)
        for t, x, y in WORDS:
            ex, ey = x + 300 + 3, -200 - y - 5     # display space: x - left, top - y (centre of a 12pt word)
            gx, gy = got[t]
            self.assertLess(abs(gx - ex), 25, t)       # the word is somewhere over its own box ...
            self.assertLess(abs(gy - ey), 8, t)
            inside = [d for d in pg.drawings if d["rect"][0] - 2 <= gx <= d["rect"][2] + 2
                      and d["rect"][1] - 2 <= gy <= d["rect"][3] + 2]
            self.assertTrue(inside, f"{t} is not over its own box")      # ... and over drawn ink
        self.assertEqual(pg.frame_shift, (300.0, -600.0))
        self.assertIsNone(pg.frame_refusal)

    def test_a_letter_of_the_word_beside_it_does_not_unprove_the_shift(self):
        """A mark set tight against its neighbour ("201" with a small letter over its edge) is still where the drawing has it."""
        at = [(f"{200 + k}", -260 + 90 * (k % 6), -300 - 90 * (k // 6)) for k in range(12)]
        pg = self._page((-300, -600, 300, -200), words=at + [("i", x + 19.5, y) for _t, x, y in at])
        raw = [(t, x, 400 - y - 9, x + 21, 400 - y + 2, "ltr") for t, x, y in at]           # as the words are read, before the shift
        self.assertEqual(pg._words_agree_with_pdfium(raw, 300, -600), (12, 12))
        self.assertEqual(pg._words_agree_with_pdfium(raw, 330, -600), (12, 0))              # (another shift: not one of them)

    def test_a_page_at_the_origin_is_untouched(self):
        pg = self._page((0, 0, 600, 400))
        self.assertIsNone(pg.frame_shift)
        self.assertIsNone(pg.frame_refusal)
        self.assertEqual(len(pg.directed_words), 12)

    def test_a_rotated_offset_page_is_refused_by_name_and_words_are_not_moved(self):
        pg = self._page((-300, -600, 300, -200), rotate=90)
        pg.directed_words
        self.assertIsNone(pg.frame_shift)
        self.assertIn("rotated 90", pg.frame_refusal)

    def test_a_shift_the_text_layer_does_not_confirm_is_not_applied(self):
        pg = self._page((-300, -600, 300, -200))
        pg._words_agree_with_pdfium = lambda raw, dx, dy: (12, 3)
        raw_x = min(x for _t, x, _y, _d in pg.directed_words)
        self.assertIsNone(pg.frame_shift)
        self.assertIn("not proven", pg.frame_refusal)
        self.assertLess(raw_x, 0)                      # still in the text layer's own frame

    def test_the_glyph_pass_refuses_only_what_was_not_proven(self):
        from lib import plan_glyph_pass as G
        self.assertIsNone(G._frame_why(self._page((-300, -600, 300, -200))))
        bad = self._page((-300, -600, 300, -200), rotate=90)
        self.assertIn("different frames", G._frame_why(bad))

    def test_tag_symbols_word_frame_takes_the_shift_from_the_page(self):
        from lib import plan_tag_symbols as pts
        boxes, note = pts.word_frame(self._page((-300, -600, 300, -200)))
        self.assertEqual(len(boxes), 12)
        self.assertIn("proven", note)


class ASeriesWithNoMechanicalSeries(unittest.TestCase):
    """Baily: A-101.00..A-106.00 and mechanical plans numbered another way - no A plan can be paired by number."""

    def _pages(self, mech_number):
        def pg(num, title, disc, page, f):
            return {"sheet_number": num, "sheet_title": title, "discipline": disc, "page_number": page,
                    "file_name": f, "page_id": f"{f}{page}", "file_id": f}
        return [pg("A-101.00", "PROPOSED 1ST FLOOR PLAN", "AR", 14, "AR.pdf"),
                pg("A-102.00", "PROPOSED 2ND FLOOR PLAN", "AR", 15, "AR.pdf"),
                pg(mech_number, "MECHANICAL 1ST FLOOR PLAN", "ME", 3, "MH.pdf")]

    def test_a_plans_run_alone_when_no_mechanical_plan_is_in_the_series(self):
        from lib import plan_derive as D
        got = D.pair_plan_sheets(self._pages("M-1.01"))
        self.assertEqual(sorted(p["sheet_number"] for p in got["arch_only"]), ["A-101.00", "A-102.00"])

    def test_a_set_with_a_mechanical_series_sheet_keeps_the_old_pairing(self):
        from lib import plan_derive as D
        got = D.pair_plan_sheets(self._pages("M-101.00"))
        self.assertEqual([a["sheet_number"] for a, _m in got["pairs"]], ["A-101.00"])
        # a floor plan with no partner is read on its own, never refused for it
        self.assertEqual([p["sheet_number"] for p in got["arch_only"]], ["A-102.00"])
        self.assertFalse(any("no mechanical partner" in why for _p, why, _r in got["refused"]))


class TheFrameShiftSitsOnTopOfTheWordsCache(unittest.TestCase):
    """The process-wide words cache holds the RAW pdfplumber words; each PlanPage shifts its own copy."""

    def setUp(self):
        from lib import plan_page as pp
        self.pp = pp
        pp._WORDS.clear()
        self.calls = 0
        real = pp._word_boxes_by_direction

        def counted(page):
            self.calls += 1
            return real(page)
        pp._word_boxes_by_direction = counted
        self.addCleanup(lambda: setattr(pp, "_word_boxes_by_direction", real))
        self.addCleanup(pp._WORDS.clear)
        d = tempfile.mkdtemp()
        self.off, self.flat = str(Path(d) / "off.pdf"), str(Path(d) / "flat.pdf")
        make_pdf(self.off, (-300, -600, 300, -200))
        make_pdf(self.flat, (0, 0, 600, 400), words=[(t, x + 300, y + 400) for t, x, y in WORDS])

    def test_a_second_read_is_a_cache_hit_and_gives_the_same_shifted_words(self):
        a, b = self.pp.PlanPage(self.off, 1), self.pp.PlanPage(self.off, 1)
        wa, wb = a.directed_word_boxes, b.directed_word_boxes
        self.assertEqual(self.calls, 1)                       # the second page never parsed the file
        self.assertEqual(wa, wb)
        self.assertEqual(a.frame_shift, (300.0, -600.0))
        self.assertEqual(b.frame_shift, (300.0, -600.0))      # shifted once, not twice
        self.assertTrue(all(0 <= w[1] <= 600 for w in wb))

    def test_the_cache_keeps_the_raw_words_and_is_never_mutated(self):
        pg = self.pp.PlanPage(self.off, 1)
        pg.directed_word_boxes
        held = self.pp._WORDS.get(self.pp._words_key(self.off, 1))
        self.assertLess(min(w[1] for w in held), 0)           # text-layer frame, not shifted
        snapshot = list(held)
        self.pp.PlanPage(self.off, 1).directed_word_boxes
        self.assertEqual(held, snapshot)
        self.assertIsNot(pg.directed_word_boxes, held)

    def test_an_unshifted_page_then_an_offset_page_each_get_their_own_frame(self):
        flat = self.pp.PlanPage(self.flat, 1)
        flat.directed_word_boxes
        off = self.pp.PlanPage(self.off, 1)
        off.directed_word_boxes
        flat2 = self.pp.PlanPage(self.flat, 1)
        flat2.directed_word_boxes
        self.assertIsNone(flat.frame_shift)
        self.assertEqual(off.frame_shift, (300.0, -600.0))
        self.assertIsNone(flat2.frame_shift)                  # a hit on the unshifted page stays unshifted
        self.assertEqual(self.calls, 2)


if __name__ == "__main__":
    unittest.main()


class AScheduledTagWithNoSymbolReadIsRefusedNotCountedAsZero(unittest.TestCase):
    """Baily p16/p17 print four pill-shaped G2 door tags; no symbol was read, so G2 had no record and was
    never checked: the floor said "count confirmed" with G2 at 0."""

    def _plan(self):
        from tests.test_a_schedule_mark_is_proven_on_the_plans import FakePage
        plan = FakePage().tag("F2", 100, 200, "rect")
        for i in range(4):
            plan.word("G2", 100 + 90 * i, 300)            # printed 4 times, no outline read round any
        return plan

    def test_zero_symbols_for_a_printed_scheduled_tag_is_refused_with_both_numbers(self):
        from lib import plan_openings as O
        f = {"DOOR SCHEDULE": {"tags": ["F2", "G2"], "kind": "door", "sheet": "A-402.00", "form": "panels_text",
                               "proof": True, "shapes": {"F2": "rect", "G2": "rect"}}}
        got = O.floor_records(self._plan(), f, None, "refused")
        self.assertEqual(got["count_refused"], [{"tag": "G2", "printed_unseated": 4}])
        self.assertEqual([r["tag"] for r in got["records"]["DOOR SCHEDULE"]], ["F2"])
        text = O._count_refused_health(got, "A-103.00", "filed")[0]["detail"]
        self.assertIn("0 tag symbol(s) read", text)
        self.assertIn("4 printed outside tables", text)

    def test_the_floors_confirmed_wording_is_withheld_for_the_refused_tag(self):
        from lib import plan_openings as O
        src = open(O.__file__, encoding="utf-8").read()
        self.assertIn("Count confirmed ONLY for the tags not refused", src)


class ARoomNameAboveItsAreaIsTheWholePrintedLabel(unittest.TestCase):
    """Legion A-100/A-101 print the name on the line above the figure: it is stored whole or the row is
    refused by name, never cut ("ROOM 19.88" for "REFUSE ROOM (SEE DET.B A-101)")."""

    @staticmethod
    def _label(name, fig, cx=300.0, y=100.0, h=8.0):
        out, words = [], name.split()
        w = [4.6 * len(t) for t in words]
        total = sum(w) + 3.0 * (len(words) - 1)
        x = cx - total / 2
        for t, wd in zip(words, w):
            out.append((t, x, y, x + wd, y + h, "ltr"))
            x += wd + 3.0
        fy = y + h + 3.0
        out.append((fig, cx - 10, fy, cx + 6, fy + h, "ltr"))
        out.append(("SF", cx + 9, fy, cx + 17, fy + h, "ltr"))
        return out

    def _names(self, name, fig="19.88"):
        from lib import plan_areas as A
        return [(p.name, p.value, p.unread) for p in A.printed_areas(self._label(name, fig)) if p.kind == "room"]

    def test_the_legion_labels_are_stored_whole(self):
        for printed in ["REFUSE ROOM (SEE DET.B A-101)", "INDOOR RECREATION AREA#1", "PARKING ATTENDANT BOOTH",
                        "ELECTRIC METERS ROOM", "EL. HWH ROOM", "BEDROOM #1", "BEDROOM #3", "STAIRCASE A"]:
            got = self._names(printed)
            self.assertEqual(got, [(printed, 19.88, "")], printed)

    def test_a_label_that_runs_into_a_dimension_is_refused_by_name_not_cut(self):
        from lib import plan_areas as A
        words = self._label("REFUSE ROOM", "19.88")
        words.append(("5'-8\"", 300 + 24, 100.0, 300 + 44, 108.0, "ltr"))     # a dimension a word space after the label
        (p,) = [p for p in A.printed_areas(words) if p.kind == "room"]
        self.assertEqual(p.name, "")
        self.assertIn("not read whole", p.unread)
        rows = A.stated_only(type("P", (), {"directed_word_boxes": words})(), "no room map")
        self.assertEqual([(r["name"], r["status"]) for r in rows], [("(label not read whole)", "refused")])
        self.assertIn("not read whole", rows[0]["why"])

    def test_a_net_or_gross_qualifier_is_never_part_of_the_name(self):
        """588 unit 4D: 'KITCHENETTE NET:' was stored as the name; NET:/GROSS: are the figure's syntax."""
        for printed, want in [("KITCHENETTE NET:", "KITCHENETTE"), ("KITCHENETTE NET", "KITCHENETTE"),
                              ("LIVING ROOM GROSS:", "LIVING ROOM"), ("living room gross", "LIVING ROOM")]:
            self.assertEqual(self._names(printed, "19"), [(want, 19.0, "")], printed)
