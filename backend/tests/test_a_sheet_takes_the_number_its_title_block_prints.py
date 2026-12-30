"""The number stored for a sheet is the one its own title block prints (lib.plan_text.own_numbers), never a mark on it that
points at another sheet, and never a height, a date or "3 OF 3".

Every drawing here is made up. The pages go the way of a real one: the file's facts, the page's layout, the one call to the
model (which answers with a sheet the page only points at), and the fields that are stored."""
import asyncio
import inspect
import json
import os
import random
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "test")

from lib import plan_extract as pe  # noqa: E402
from lib import plan_text as pt  # noqa: E402
from lib import plan_title_block as tb  # noqa: E402
from test_a_sheet_is_named_by_what_it_prints import H, W, pdf  # noqa: E402


def mark(number, x, y, size=9, digit="1"):
    """A section mark: its own digit over the sheet it is drawn on."""
    return [(digit, x + 1.6 * size, y - 1.3 * size, size), (number, x, y, size)]


def left_marks(size=9):
    """Section marks down the left edge, each pointing at another sheet."""
    return [t for k, n in enumerate(("Q-300.00", "Q-301.00", "Q-300.00", "Q-302.00")) for t in mark(n, 40, 150 + 120 * k, size, str(k + 1))]


def drawing():
    return [("KITCHEN", 420, 320, 9), ("BEDROOM", 560, 420, 9), ("12'-0\"", 480, 250, 8), ("SEE Q-500.00 FOR DETAILS", 620, 520, 8),
            ("1. ALL WORK SHALL CONFORM TO THE CODE AND TO THE RULES OF THE DEPARTMENT", 300, 620, 8)]


def right(number, size=26, title="THIRD FLOOR PLAN", x=1050, y=765):
    return [("PROJECT:", 1050, 500, 8), ("SHEET TITLE:", 1050, 600, 8), (title, 1050, 620, 11), ("SCALE:", 1050, 660, 8), ("DATE:", 1050, 680, 8),
            ("03.12.24", 1090, 680, 8), (number, x, y, size)]


def bottom(number, size=26):
    return [("PROJECT:", 60, 710, 8), ("DRAWING TITLE:", 300, 710, 8), ("THIRD FLOOR PLAN", 300, 730, 11), ("SCALE:", 560, 710, 8), ("DATE:", 660, 710, 8),
            (number, 700, 765, size)]


def left(number, size=26):
    return [("PROJECT:", 30, 500, 8), ("SHEET TITLE:", 30, 600, 8), ("THIRD FLOOR PLAN", 30, 620, 11), ("SCALE:", 30, 660, 8), ("DATE:", 30, 680, 8),
            (number, 30, 765, size)]


def stored(pages, model="Q-300.00", rotate=0):
    """[{"sheet_number", ...}]: what every page of the file is stored with; `model`: what the model says each time."""
    asked = []

    async def says(_image, prompt, _most):
        asked.append(prompt)
        return json.dumps({"sheet_number": model, "sheet_title": "THIRD FLOOR PLAN", "sheet_type": "plan"}), "stop"
    out = []
    with tempfile.TemporaryDirectory() as tmp:
        path = str(Path(tmp) / "set.pdf")
        Path(path).write_bytes(pdf(pages, rotate))
        ctx = pt.file_context(path)
        for n in range(1, len(pages) + 1):
            read = ctx["sheet_reads"].get(n) or {}
            kw = {"printed": read.get("printed")} if "printed" in inspect.signature(pe.extract_vector_page).parameters else {}
            got = asyncio.run(pe.extract_vector_page(image_b64="", layout=pt.page_layout_at(path, n), vlm_call=says,
                                                     drawing_index=ctx["drawing_index"], drawing_titles=ctx["drawing_titles"], **kw))
            out.append(dict(tb.page_fields(read, got["fields"]["sheet_number"], got["fields"]["sheet_title"]),
                            flags=got["flags"]["title_block"], prompt=asked[-1]))
    return out


class TheSheetsOwnNumber(unittest.TestCase):
    def names(self, pages, **kw):
        return [p["sheet_number"] for p in stored(pages, **kw)]

    def test_section_marks_along_the_other_edge_do_not_name_the_sheet(self):
        got = stored([drawing() + left_marks() + right("Q-101.00")])
        self.assertEqual(got[0]["sheet_number"], "Q-101.00")
        self.assertIn("sheet_number_corrected", got[0]["flags"])
        block = got[0]["prompt"].split("TITLE BLOCK TEXT:")[1].split(">>>")[0]
        self.assertIn("Q-101.00", block)                        # and the model reads the edge the number stands in
        self.assertNotIn("Q-300.00", block)

    def test_the_block_at_any_edge_of_a_page_turned_any_way(self):
        for rotate in (0, 90, 180, 270):
            for block in (right, bottom):
                with self.subTest(rotate=rotate, block=block.__name__):
                    self.assertEqual(self.names([drawing() + left_marks() + block("Q-102.00")], rotate=rotate), ["Q-102.00"])
        far = [(t[0], W - 200, *t[2:]) for t in left_marks()]
        self.assertEqual(self.names([drawing() + far + left("Q-103.00")]), ["Q-103.00"])

    def test_a_number_set_in_two_pieces(self):
        self.assertEqual(self.names([drawing() + left_marks() + right("Q-", x=1040) + [("101.00", 1040 + 29.5, 765, 26)]]), ["Q-101.00"])
        self.assertEqual(self.names([drawing() + left_marks() + right("Q-104", x=1040) + [(".00", 1040 + 73.8, 765, 26)]]), ["Q-104.00"])
        self.assertEqual(self.names([drawing() + left_marks() + right("Q-", x=1080, y=738) + [("105.00", 1056, 765, 26)]]), ["Q-105.00"])

    def test_two_trades_on_one_sheet(self):
        self.assertEqual(self.names([drawing() + left_marks() + right("SP/SD-002.00", size=20)]), ["SP/SD-002.00"])

    def test_a_number_beside_its_place_in_the_set(self):
        self.assertEqual(self.names([drawing() + left_marks() + right("Q-101.00") + [("3 OF 12", 1100, 785, 8)]]), ["Q-101.00"])

    def test_the_place_is_never_read_into_the_number(self):
        for text, n in (("A.0.1 3 OF 12", "A.0.1"), ("A.0.13 OF 12", None), ("A-101.00 16 OF 31", "A-101.00"), ("A-101.0016 OF 31", "A-101.00"),
                        ("SHEET NO. A-101", "A-101"), ("P-202.00 of 19", "P-202.00"), ("A.0.1.3OF12", None), ("SEE A-101", None), ("EL.30.27", None)):
            self.assertEqual(pt._own_line(text), n, text)

    def test_a_number_far_larger_than_all_else(self):
        self.assertEqual(self.names([drawing() + left_marks() + right("Q-303.00", size=44, x=1010)]), ["Q-303.00"])

    def test_a_sheet_that_lists_the_others(self):
        listed = [(f"Q-{n}.00  FLOOR PLAN", 40, 120 + 14 * k, 9) for k, n in enumerate(range(100, 120))]
        self.assertEqual(self.names([drawing() + listed + right("T-001.00")]), ["T-001.00"])

    def test_heights_dates_and_places_are_no_sheets(self):
        heights = [(t, 30, 150 + 60 * k, 12) for k, t in enumerate(("EL.30.27", "EL.41.05", "DEC.12.24", "SEC.4.13", "3 OF 12", "B00123456-I1"))]
        self.assertEqual(self.names([drawing() + heights + right("Q-201.00")], model="EL.30.27"), ["Q-201.00"])
        # and with no number printed at all, none is stored
        self.assertEqual(self.names([drawing() + heights + right("")], model="EL.30.27"), [None])
        for t in ("EL.30.27", "el. 30.27", "DEC.12.24", "SEC.4.13", "3 OF 12", "F", "0"):
            self.assertFalse(pt.looks_like_a_sheet_number(t) or tb.is_number(t), t)
        for t in ("A.0.1", "A-101.00", "EL-101.00", "SP/SD-002.00", "FA-001"):
            self.assertTrue(pt.looks_like_a_sheet_number(t) and tb.is_number(t), t)

    def test_what_is_not_proven_stays_as_it_was(self):
        # two numbers of one size, each in the corner of a title block: neither is the larger
        two = drawing() + left_marks() + right("Q-101.00") + [("Q-102.00", 1050, 735, 26)]
        got = stored([two], model="Q-102.00")
        self.assertIsNone(pt.own_numbers([pt.printed_numbers(_page(two))]).get(1))
        self.assertNotIn("sheet_number_from_its_own_title_block", got[0]["flags"])
        # one mark near an edge and no number of the sheet's own: a mark is not one
        lone = drawing()[:3] + mark("Q-300.00", 1080, 300, 30) + right("")
        self.assertEqual(pt.own_numbers([pt.printed_numbers(_page(lone))]), {})
        # a small reference beside a number twice its size
        small = drawing() + [("Q-900.00", 600, 300, 40)] + right("Q-101.00", size=20)
        self.assertEqual(pt.own_numbers([pt.printed_numbers(_page(small))]), {})

    def test_the_cell_the_other_sheets_have_theirs_in_proves_one(self):
        # sections: the marks on the sheet are nearly as large as its number, so its size alone says nothing
        sheets = [drawing() + left_marks() + right(f"Q-10{k}.00") for k in range(1, 5)]
        odd = drawing() + left_marks(size=21) + right("Q-105.00")
        self.assertEqual(self.names(sheets + [odd]), [f"Q-10{k}.00" for k in range(1, 6)])
        found = [pt.printed_numbers(_page(p)) for p in sheets + [odd]]
        self.assertEqual(pt.own_numbers(found)[5]["how"], "place")
        self.assertNotIn(1, pt.own_numbers(found[-1:]))


class AScan(unittest.TestCase):
    def read(self, says):
        async def call(_image, _prompt, _most):
            return json.dumps({"sheet_number": says, "sheet_title": "SURVEY"}), "stop"
        return asyncio.run(pe.extract_page(image_b64="", page_text="", vlm_call=call))

    def test_what_has_not_the_shape_of_a_number_is_not_one(self):
        for says in ("3 OF 3", "F", "0", "Page 2 of 2", "EL.30.27", "12/04/24", "PG 1", "SH2", "1"):
            got = self.read(says)
            self.assertIsNone(got["fields"]["sheet_number"], says)
            self.assertEqual(got["fields"]["sheet_number_misread"], says)
            self.assertIn("sheet_number_not_one", got["flags"]["title_block"])

    def test_a_number_is_kept(self):
        for says in ("A-101.00", "S-2", "A101", "A1", "S2", "A.0.1", "SP/SD-002.00"):
            self.assertEqual(self.read(says)["fields"]["sheet_number"], says)


def _page(items):
    """The lines of one page, as plan_title_block.page_text gives them, without a PDF."""
    words = [(w, x, y - size, x + 0.56 * size * len(w), y, "ltr") for t, x, y, size, *_r in items if t for w in [t]]
    return {"w": W, "h": H, "lines": tb.lines_from_words(words)}


class NoNumberThatIsNotPrintedAndNoSmallMarkOverALargeNumber(unittest.TestCase):
    """Thousands of made-up title blocks."""

    def file(self, rnd):
        block, base, pages = rnd.choice((right, bottom, left)), rnd.uniform(14, 40), []
        for _k in range(rnd.randint(1, 6)):
            p = rnd.choice("ABMPSZ") + rnd.choice(("", "", "D"))
            own = rnd.choice((f"{p}-{rnd.randint(1, 999):03d}.00", f"{p}-{rnd.randint(1, 999):03d}", f"{p}.{rnd.randint(0, 9)}.{rnd.randint(0, 12)}",
                              f"SP/SD-{rnd.randint(1, 99):03d}.00"))
            size, items = base * rnd.uniform(0.95, 1.05), drawing()
            shown = own if rnd.random() < 0.85 else ""
            if shown and "-" in shown and rnd.random() < 0.25:
                a, b = shown.split("-", 1)
                items += block(a + "-", size)
                t, x, y, s = items[-1]
                items.append((b, x + 0.56 * s * len(t) + 1, y, s))
            else:
                items += block(shown, size)
            others = set()
            for _m in range(rnd.randint(0, 14)):
                n = f"{rnd.choice('ABMPS')}-{rnd.randint(100, 999)}" + rnd.choice(("", ".00"))
                if pt._same_sheet(n, own):
                    continue
                s = base * (rnd.uniform(0.25, 0.62) if rnd.random() < 0.8 else rnd.uniform(0.7, 2.5))
                at = (rnd.choice((rnd.uniform(10, 180), rnd.uniform(250, 900))), rnd.uniform(60, 480))
                others.add((n, s))
                items += rnd.choice((lambda: mark(n, *at, s), lambda: [(n, *at, s)], lambda: [("SEE " + n + " FOR MORE", *at, s)]))()
            items += [(rnd.choice(("EL.30.27", "EL.9.50", "JAN.05.24", "3 OF 12", "B00123456-S1", "D-6", "W12", "110.3.4")), rnd.uniform(10, 900),
                       rnd.uniform(60, 480), base * rnd.uniform(0.3, 1.5)) for _x in range(3)]
            pages.append((items, shown, size, others))
        return pages

    def test_it_holds_for_every_one(self):
        proven = right_ones = clear = 0
        for seed in range(1500):
            rnd = random.Random(seed)
            pages = self.file(rnd)
            got = pt.own_numbers([pt.printed_numbers(_page(items)) for items, *_x in pages])
            for k, (items, own, size, others) in enumerate(pages, 1):
                n = (got.get(k) or {}).get("n")
                largest = max((s for _n, s in others), default=0)
                if n:
                    proven += 1
                    printed = re.sub(r"\s+", "", "|".join(str(t[0]) for t in items))
                    self.assertTrue(n in printed or n in printed.replace("-|", "-"), (seed, k, n))
                    if own and n != own:
                        self.assertGreater(max(s for m, s in others if m == n), size / 1.2, (seed, k, n, own))
                    if own and size > 1.2 * largest:
                        self.assertEqual(n, own, (seed, k))
                if own and size >= 1.7 * largest and size >= 1.7 * 9:
                    clear += 1
                    right_ones += n == own
        self.assertGreater(proven, 1200)
        self.assertGreater(right_ones / clear, 0.9, (right_ones, clear))


if __name__ == "__main__":
    unittest.main()
