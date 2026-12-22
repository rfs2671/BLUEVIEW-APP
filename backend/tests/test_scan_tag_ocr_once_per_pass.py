"""A scanned plan set's tags are OCR'd ONCE per page per pass.

open_page() returns a NEW page object on every call, so the read cached on the
page (`_tag_ocr_cache`) never survived from the proof (prove_marks) to the
openings stage: the same picture was read twice. The pass now owns a dict
(plan_glyph_pass.masked) that both stages find the read in."""
import inspect
import unittest
from unittest import mock

from lib import plan_glyph_pass as gp
from lib import plan_openings as po
from lib import plan_tag_ocr as pto
from lib import plan_tag_symbols as pts

PAGE = {"page_id": "p1", "file_id": "f", "page_number": 3}
READS = [{"x": 10.0, "y": 20.0, "box": [0, 0, 1, 1], "shape": "hex", "text": "W3", "conf": 0.9,
          "reads": 9, "why": None, "votes": {"W3": 9}}]
FAMS = {"windows": {"tags": ["W3"], "shapes": {"W3": "hexagon"}}}


class FakePage:
    width, height, rotation, path, page_number = 100.0, 100.0, 0, "x.pdf", 3


def counted(passes):
    """Run the two stages' read (ocr_symbols_of) once each on pages from a
    fresh-object open_page; return how many times the OCR ran."""
    calls = []

    def fake_read(page, skip=()):
        calls.append(1)
        return [dict(r) for r in READS]

    with mock.patch.object(pto, "read_page_tags", fake_read), \
            mock.patch.object(pts, "word_frame", return_value=([], "")), \
            mock.patch.object(po, "all_marks", return_value=["W3"]):
        outs = []
        for op in passes:
            outs.append([po.ocr_symbols_of(op(PAGE), FAMS), po.ocr_symbols_of(op(PAGE), FAMS)])
    return calls, outs


class OnceFlow(unittest.TestCase):
    def test_two_stages_one_ocr(self):
        op = gp.masked(lambda p: FakePage(), {})
        calls, outs = counted([op])
        self.assertEqual(len(calls), 1)
        self.assertEqual(outs[0][0], outs[0][1])

    def test_without_the_pass_dict_it_is_read_twice(self):
        # the control: this is what every stage did before
        calls, _ = counted([gp.masked(lambda p: FakePage())])
        self.assertEqual(len(calls), 2)

    def test_two_passes_do_not_share(self):
        calls, _ = counted([gp.masked(lambda p: FakePage(), {}), gp.masked(lambda p: FakePage(), {})])
        self.assertEqual(len(calls), 2)

    def test_a_masked_viewport_is_its_own_key(self):
        store = {}
        op = gp.masked(lambda p: FakePage(), store)
        a = op(dict(PAGE, viewport_bbox=[0, 0, 5, 5], viewport_others=[[6, 6, 9, 9]]))
        b = op(dict(PAGE, viewport_bbox=[6, 6, 9, 9], viewport_others=[[0, 0, 5, 5]]))
        self.assertNotEqual(a._tag_ocr_shared[1], b._tag_ocr_shared[1])

    def test_run_pass_hands_every_stage_the_pass_dict(self):
        self.assertIn("masked(open_page, {})", inspect.getsource(gp.run_pass))


if __name__ == "__main__":
    unittest.main()
