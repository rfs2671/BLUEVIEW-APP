"""A sheet's number and title come from its own text layer (lib.plan_title_block).

Every PDF here is generated: invented sheets, in the layouts and rotations title
blocks come in."""
import logging
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "test")

from lib import plan_text as pt  # noqa: E402
from lib import plan_title_block as tb  # noqa: E402

W, H = 1224.0, 792.0


def _esc(s):
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def pdf(pages, rotate=0):
    """Pages of [(text, x, y_from_top, size[, "up"])] placed in DISPLAY space,
    written as a page with /Rotate `rotate`."""
    uw, uh = (H, W) if rotate in (90, 270) else (W, H)

    def place(x, y, up):
        # display (x, y down) -> user space, and the text direction
        if rotate == 90:
            ux, uy, m = y, x, (0, 1, -1, 0)
        elif rotate == 180:
            ux, uy, m = W - x, y, (-1, 0, 0, -1)
        elif rotate == 270:
            ux, uy, m = H - y, W - x, (0, -1, 1, 0)
        else:
            ux, uy, m = x, H - y, (1, 0, 0, 1)
        if up:                                  # reads up the sheet
            a, b, c, d = m
            m = (c, d, -a, -b)
        return (*m, ux, uy)

    objs = [b"<< /Type /Catalog /Pages 2 0 R >>"]
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(len(pages)))
    objs.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode())
    objs.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    for i, items in enumerate(pages):
        ops = []
        for item in items:
            text, x, y, size = item[:4]
            tm = " ".join(f"{v:g}" for v in place(x, y, len(item) > 4))
            ops.append(f"BT /F1 {size} Tf {tm} Tm ({_esc(text)}) Tj ET")
        stream = " ".join(ops)
        objs.append((f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {uw:g} {uh:g}] /Rotate {rotate} "
                     f"/Resources << /Font << /F1 3 0 R >> >> /Contents {5 + 2 * i} 0 R >>").encode())
        objs.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream".encode())
    out = b"%PDF-1.4\n"
    offsets = []
    for k, obj in enumerate(objs, start=1):
        offsets.append(len(out))
        out += f"{k} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return out


SHEETS = [("Q-101.00", ["GROUND FLOOR PLAN"]), ("Q-102.00", ["SECOND FLOOR PLAN"]),
          ("Q-103.00", ["THIRD FLOOR PLAN"]), ("Q-104.00", ["ROOF PLAN"])]


def right_block(number, title, label="SHEET TITLE:"):
    out = [("EXAMPLE ARCHITECT PC", 1060, 40, 10), ("12 SAMPLE ROAD", 1060, 54, 9),
           ("SCALE:", 1060, 600, 8), ("AS NOTED", 1060, 612, 9)]
    if label:
        out.append((label, 1060, 640, 8))
    for k, line in enumerate(title):
        out.append((line, 1064, 662 + 18 * k, 14))
    out += [("SHEET NUMBER:", 1060, 728, 8), (number, 1066, 760, 24)]
    return out


def bottom_block(number, title, label="DRAWING TITLE"):
    out = [("EXAMPLE ENGINEERS", 40, 740, 10), ("DRAWN BY:", 400, 735, 8)]
    if label:
        out.append((label, 700, 725, 8))
    for k, line in enumerate(title):
        out.append((line, 700, 746 + 16 * k, 13))
    out += [("DWG NO.", 1090, 725, 8), (number, 1090, 765, 24)]
    return out


def body():
    return [("W1", 300, 300, 9), ("12'-0\"", 420, 410, 8), ("A-500", 700, 200, 8), ("KITCHEN", 500, 350, 10)]


def read(pages, rotate=0):
    with tempfile.TemporaryDirectory() as tmp:
        path = str(Path(tmp) / "set.pdf")
        Path(path).write_bytes(pdf(pages, rotate))
        return pt.file_context(path)["sheet_reads"]


def named(reads, n, model=None, number=None):
    return tb.page_fields(reads.get(n), number, model)


class TitleBlocksInManyLayouts(unittest.TestCase):

    def check(self, block, rotate, label=...):
        kw = {} if label is ... else {"label": label}
        reads = read([body() + block(num, title, **kw) for num, title in SHEETS], rotate)
        for n, (num, title) in enumerate(SHEETS, 1):
            got = named(reads, n)
            self.assertEqual(got["sheet_number"], num, (rotate, n, reads.get(n)))
            self.assertEqual(got["sheet_title"], " ".join(title), (rotate, n, reads.get(n)))
            self.assertEqual(got["title_read"]["status"], tb.SINGLE)

    def test_right_hand_block_at_every_rotation(self):
        for r in (0, 90, 180, 270):
            self.check(right_block, r)

    def test_bottom_block_at_every_rotation(self):
        for r in (0, 90, 180, 270):
            self.check(bottom_block, r)

    def test_no_label_the_block_beside_the_number(self):
        self.check(right_block, 0, label=None)
        self.check(right_block, 270, label=None)

    def test_a_title_wrapped_over_three_lines(self):
        pages = [body() + right_block(num, ["PROPOSED", title[0].rsplit(" ", 1)[0], "PLAN"])
                 for num, title in SHEETS[:3]]
        got = named(read(pages), 2)
        self.assertEqual(got["sheet_title"], "PROPOSED SECOND FLOOR PLAN")

    def test_a_label_with_its_title_on_the_same_line(self):
        pages = [body() + right_block(num, [], label=f"SHEET TITLE: {title[0]}") for num, title in SHEETS]
        self.assertEqual(named(read(pages), 3)["sheet_title"], "THIRD FLOOR PLAN")

    def test_a_title_block_whose_text_runs_up_the_sheet(self):
        pages = []
        for num, title in SHEETS:
            pages.append(body() + [("SHEET TITLE:", 1100, 560, 9, "up"), (title[0], 1124, 560, 14, "up"),
                                   (num, 1180, 560, 24, "up")])
        reads = read(pages)
        for n, (num, title) in enumerate(SHEETS, 1):
            got = named(reads, n)
            self.assertEqual((got["sheet_number"], got["sheet_title"]), (num, title[0]), reads.get(n))

    def test_other_ways_of_numbering_sheets(self):
        nums = ["Q101", "Q.102", "QQ-103", "Q1.04"]
        reads = read([body() + right_block(n, t) for n, (_x, t) in zip(nums, SHEETS)])
        self.assertEqual([named(reads, i)["sheet_number"] for i in range(1, 5)], nums)

    def test_a_bubble_in_the_drawing_is_never_the_number(self):
        pages = [body() + right_block(num, title) for num, title in SHEETS]
        pages.append(body() + [("A-501", 1150, 120, 9)])           # a page with no title block
        self.assertIsNone(named(read(pages), 5)["sheet_number"])


class WhatIsNotATitle(unittest.TestCase):

    def test_a_page_counter_under_the_number(self):
        pages = [body() + right_block(num, title, label=None) + [(f"{k} of 4", 1066, 778, 16)]
                 for k, (num, title) in enumerate(SHEETS, 1)]
        self.assertEqual(named(read(pages), 2)["sheet_title"], "SECOND FLOOR PLAN")

    def test_tightly_set_lines_are_one_title(self):
        pages = [body() + right_block(num, [], label=None) + [(f"{level} FLOOR SANITARY", 1064, 680, 18),
                                                              ("& STORM PLAN", 1064, 696, 18)]
                 for (num, _t), level in zip(SHEETS, ("CELLAR", "FIRST", "SECOND", "THIRD"))]
        self.assertEqual(named(read(pages), 1)["sheet_title"], "CELLAR FLOOR SANITARY & STORM PLAN")

    def test_drawing_text_left_of_the_title_cell(self):
        pages = [body() + right_block(num, title) + [("REINF.", 1010, 655, 9)] for num, title in SHEETS]
        self.assertEqual(named(read(pages), 3)["sheet_title"], "THIRD FLOOR PLAN")

    def test_a_number_drawn_twice_to_look_bold(self):
        pages = [body() + right_block(num, title) + [(num, 1066.4, 760, 24)] for num, title in SHEETS]
        self.assertEqual(named(read(pages), 4)["sheet_number"], "Q-104.00")


class SourcesAgreeOrAreBothNamed(unittest.TestCase):

    def pages(self, captions, titles=SHEETS):
        out = []
        for (num, title), cap in zip(titles, captions):
            extra = [(cap, 120, 690, 14), ('SCALE: 1/4" = 1\'-0"', 120, 706, 9)] if cap else []
            out.append(body() + extra + right_block(num, title))
        return out

    def test_caption_that_names_the_same_floor_settles_it(self):
        reads = read(self.pages(["GROUND FLOOR PLAN", "2ND FLOOR PLAN", None, None]))
        self.assertEqual(named(reads, 1)["title_read"]["status"], tb.SETTLED)
        self.assertEqual(named(reads, 2)["title_read"]["status"], tb.SETTLED)
        self.assertEqual(named(reads, 3)["title_read"]["status"], tb.SINGLE)

    def test_caption_that_names_another_floor_is_a_conflict_and_neither_is_chosen(self):
        got = named(read(self.pages(["FIFTH FLOOR PLAN", None, None, None])), 1)
        self.assertEqual(got["title_read"]["status"], tb.CONFLICT)
        self.assertIsNone(got["sheet_title"])
        self.assertEqual(got["title_read"]["sources"]["title_block"], "GROUND FLOOR PLAN")
        self.assertEqual(got["title_read"]["sources"]["caption"], ["FIFTH FLOOR PLAN"])

    def test_the_drawing_list_on_the_cover_is_a_second_source(self):
        cover = [("DRAWING LIST", 100, 80, 14)]
        for k, (num, title) in enumerate(SHEETS + [("Q-200.00", ["DETAILS"])]):
            cover += [(num, 100, 120 + 20 * k, 10), (title[0], 220, 120 + 20 * k, 10)]
        pages = [body() + cover + right_block("T-001.00", ["TITLE SHEET"])]
        pages += [body() + right_block(num, title) for num, title in SHEETS]
        reads = read(pages)
        got = named(reads, 3)
        self.assertEqual(got["title_read"]["status"], tb.SETTLED)

    def test_the_paid_title_is_never_overridden(self):
        reads = read(self.pages([None] * 4))
        same = named(reads, 1, model="GROUND FLOOR PLAN")
        self.assertEqual(same["title_read"]["status"], tb.SETTLED)
        other = named(reads, 1, model="SIXTH FLOOR PLAN")
        self.assertEqual(other["sheet_title"], "SIXTH FLOOR PLAN")
        self.assertEqual(other["title_read"]["status"], tb.CONFLICT)
        self.assertEqual(other["title_read"]["sources"]["title_block"], "GROUND FLOOR PLAN")

    def test_a_number_the_indexer_already_had_is_kept_and_one_it_had_not_is_the_printed_one(self):
        # the indexer has weighed the proven number itself (plan_extract.extract_vector_page), and may have had reason to refuse it
        reads = read(self.pages([None] * 4))
        self.assertEqual(reads[1]["printed"], "Q-101.00")
        self.assertEqual(named(reads, 1, number="Q-999.00")["sheet_number"], "Q-999.00")
        self.assertEqual(named(reads, 2)["sheet_number"], reads[2]["printed"])

    def test_nothing_printed_is_missing(self):
        got = named(read([body()]), 1)
        self.assertEqual((got["sheet_number"], got["sheet_title"], got["title_read"]["status"]),
                         (None, None, tb.MISSING))


class OnePageThatWillNotReadCostsThatPage(unittest.TestCase):

    def test_the_title_read_of_one_page_fails(self):
        real = tb.page_text
        calls = []

        def flaky(page):
            calls.append(1)
            if len(calls) == 2:
                raise ValueError("injected")
            return real(page)
        tb.page_text = flaky
        logging.disable(logging.CRITICAL)
        try:
            reads = read([body() + right_block(n, t) for n, t in SHEETS])
        finally:
            tb.page_text = real
            logging.disable(logging.NOTSET)
        self.assertEqual(sorted(reads), [1, 3, 4])

    def test_the_text_layer_of_one_page_fails(self):
        real = pt.layout_from_dict

        def flaky(*a, **k):
            if k.get("page_number") == 2:
                raise ValueError("injected")
            return real(*a, **k)
        pt.layout_from_dict = flaky
        logging.disable(logging.CRITICAL)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                path = str(Path(tmp) / "set.pdf")
                Path(path).write_bytes(pdf([body() + right_block(n, t) for n, t in SHEETS]))
                ctx = pt.file_context(path)
        finally:
            pt.layout_from_dict = real
            logging.disable(logging.NOTSET)
        self.assertEqual(ctx["page_count"], 4)
        self.assertEqual((len(ctx["texts"]), ctx["texts"][1], len(ctx["title_texts"])), (4, "", 4))
        self.assertIn("THIRD FLOOR PLAN", ctx["texts"][2])


if __name__ == "__main__":
    unittest.main()
