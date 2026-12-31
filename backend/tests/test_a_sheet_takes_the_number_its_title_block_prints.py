"""The number stored for a sheet is the one its own title block prints (lib.plan_text.own_numbers), never a mark on it that
points at another sheet, and never a height, a date or "3 OF 3".

Every drawing here is made up. The pages go the way of a real one: the file's facts, the page's layout, the one call to the
model (which reads no number, unless a test says what it reads), and the fields that are stored."""
import asyncio
import copy
import inspect
import json
import os
import random
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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


def stored(pages, model="", rotate=0):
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
        self.assertEqual(stored([drawing() + left_marks() + right("Q-101.00")], model="Q-101.00")[0]["sheet_number"], "Q-101.00")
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


def shown(pages, says=(), rule=True):
    """[(number, why it is not sure)] of the pages of a file whose text is `pages`, without a PDF; `says`: what the model reads on
    each page. `rule` False: what the pages were stored under before a number could be proven."""
    texts, unsure = [_page(items) for items in pages], {}
    many = "unsure" in inspect.signature(pt.own_numbers).parameters
    found = [pt.printed_numbers(p) for p in texts]
    proven = pt.own_numbers(found, *([unsure] if many else [])) if rule else {}
    out = []
    for i, p in enumerate(texts, 1):
        async def call(_image, _prompt, _most, i=i):
            return json.dumps({"sheet_number": says[i - 1] if says else "", "sheet_title": "THIRD FLOOR PLAN"}), "stop"
        layout = {"text": "\n".join(ln["text"] for ln in p["lines"]), "width": W, "height": H, "tables": [], "page_number": i,
                  "blocks": [{"bbox": list(ln["box"]), "text": ln["text"], "lines": [ln["text"]], "line_bboxes": [list(ln["box"])]} for ln in p["lines"]]}
        read = {"printed": proven[i]["n"]} if i in proven else {}
        try:                                                    # it waits for nothing, so it needs no loop of its own
            pe.extract_vector_page(image_b64="", layout=layout, vlm_call=call, printed=read.get("printed")).send(None)
        except StopIteration as done:
            got = done.value
        flags = got["flags"]["title_block"]
        why = unsure.get(i) or ("sheet_number_not_sure" in flags or "sheet_number_ambiguous" in flags) and pt.SEVERAL_NUMBERS or None
        n = tb.page_fields(read, got["fields"]["sheet_number"], None)["sheet_number"]
        if rule and n and not why and hasattr(pt, "number_doubt"):              # as the server asks it (_number_doubt)
            why = pt.number_doubt(n, pt.number_facts(found, i, {k: o["n"] for k, o in proven.items()}))
        out.append((n, why))
    return out


def beside(number, size, caption="REFERENCE SHEET:", x=1050, y=560):
    """Another sheet's number in the title block, under a line that says what it is there for."""
    return [(caption, x, y - size, 8), (number, x, y, size)]


class ALargerNumberIsNotTheSheetsOwn(unittest.TestCase):
    """A title block prints the sheet it refers to, replaces or was copied from, and may print that one larger than its own."""

    def one(self, items, says=""):
        return shown([items], [says])[0]

    def test_a_larger_reference_in_the_same_block(self):
        for own, size, ref in (("Q-101.00", 12, 20), ("Q-101.00", 16, 26), ("SHEET NO. Q-101.00", 12, 20), ("Q-101.00", 9, 30)):
            for caption in ("REFERENCE SHEET:", "SUPERSEDES DWG:", "SEE", "MATCH LINE", "CONT. ON", "KEY:"):
                page = drawing() + right(own, size=size) + beside("Q-301.00", ref, caption)
                self.assertEqual(self.one(page, "Q-101.00"), ("Q-101.00", pt.SEVERAL_NUMBERS), (own, size, ref, caption))
                self.assertEqual(self.one(page), (shown([page], rule=False)[0][0], pt.SEVERAL_NUMBERS), (own, size, ref, caption))
        issue = drawing() + right("Q-101.00", size=12) + beside("Q-101.01", 20, "SUPERSEDES DWG:")
        self.assertEqual(self.one(issue, "Q-101.00"), ("Q-101.00", pt.SEVERAL_NUMBERS))

    def test_a_copied_title_block_with_larger_letters(self):
        got = self.one(drawing() + right("Q-101.00", size=14) + left("Q-301.00", size=24), "Q-101.00")
        self.assertEqual(got, ("Q-101.00", pt.SEVERAL_NUMBERS))

    def test_words_that_make_it_another_sheets(self):
        for word in ("REFERENCE SHEET:", "SEE", "SUPERSEDES", "REPLACES DWG", "MATCH LINE", "CONT. ON", "CONTINUED FROM SHEET:"):
            page = drawing() + right("") + beside("Q-301.00", 26, word)
            self.assertEqual(pt.own_numbers([pt.printed_numbers(_page(page))]), {}, word)
            self.assertTrue(self.one(page)[1], word)
        # a note of the drawing that begins with SEE, further off than a line, says nothing about the number
        far = drawing() + right("Q-101.00", size=46) + [("SEE STRUCTURAL PLANS FOR DETAILS", 1050, 700, 9)]
        self.assertEqual(self.one(far), ("Q-101.00", None))

    def test_the_model_read_another_number_that_the_page_prints(self):
        page = drawing() + right("Q-101.00") + [("SEE Q-105.00", 1050, 560, 8)]
        self.assertEqual(self.one(page, "Q-101"), ("Q-101.00", None))
        self.assertEqual(self.one(page, "Q-105.00"), ("Q-105.00", pt.SEVERAL_NUMBERS))      # as it was, and not sure
        self.assertEqual(self.one(page, "Q-777.00"), ("Q-101.00", pt.SEVERAL_NUMBERS))      # not in the page's text: maybe drawn as lines

    def test_a_number_of_another_look(self):
        for own in ("A101", "A1.01", "A-1", "A-10", "A-101.1", "A-1001", "SK-1", "1/A-101"):
            page = drawing() + right(own) + [("S-201.00", 1050, 560, 14)]
            self.assertEqual(pt.own_numbers([pt.printed_numbers(_page(page))]), {}, own)
        for other in ("ALT-1", "PAGE 10 OF 16", "PHASE 2"):
            self.assertEqual(self.one(drawing() + right("Q-101.00") + [(other, 1050, 540, 30)]), ("Q-101.00", None), other)

    def test_one_number_for_two_pages(self):
        got = shown([drawing() + right("Q-101.00"), drawing() + right("") + [("Q-101.00", 1050, 765, 26)], drawing() + right("Q-103.00")])
        self.assertEqual([w for _n, w in got], [pt.ONE_NUMBER_TWICE, pt.ONE_NUMBER_TWICE, None])
        self.assertEqual(shown([drawing() + right("Q-101.00"), drawing() + right("Q-102.00", size=12) + beside("Q-101.00", 22)], ["", "Q-102.00"])[1][0], "Q-102.00")

    def test_a_page_stored_under_the_number_of_another_page(self):
        # page 3 has its own number drawn as lines, and prints only another sheet's: that one is stated on two pages of one file
        def six(ref):
            return [drawing() + (right("") + [(ref, 1050, 560, 14)] if k == 2 else right(f"Q-{101 + k}.00")) for k in range(6)]
        for ref, own in (("Q-104.00", 3), ("Q-102.00", 1), ("Q-106.00", 5)):
            got = shown(six(ref))
            self.assertEqual([i for i, (_n, why) in enumerate(got) if why], sorted((2, own)), ref)
            self.assertEqual({got[2][0], got[own][0]}, {ref})
            self.assertEqual(got[own][1], pt.ONE_NUMBER_TWICE)
        # a reference on a page that prints its own number too takes nothing away from the sheet it names
        got = shown([drawing() + right(f"Q-10{k}.00") + ([("Q-104.00", 1050, 560, 9)] if k == 2 else []) for k in range(1, 6)])
        self.assertEqual(got[3], ("Q-104.00", None))

    def test_a_reference_where_the_other_sheets_have_their_number(self):
        four = [drawing() + right(f"Q-10{k}.00") for k in range(1, 5)]
        odd = drawing() + [t for t in right("") if t[0]] + [("Q-105.00", 1050, 700, 12), ("Q-301.00", 1050, 765, 26)]
        for page in (odd, drawing() + left("Q-105.00") + [("Q-301.00", 1050, 765, 26)]):
            got = shown(four + [page], [""] * 4 + ["Q-105.00"])
            self.assertEqual(got[:4], [(f"Q-10{k}.00", None) for k in range(1, 5)])
            self.assertEqual(got[4], ("Q-105.00", pt.SEVERAL_NUMBERS))

    def test_the_marks_and_the_lists_of_a_drawing_stand_in_nobodys_way(self):
        # an elevation mark next to the title block (its digit beside it, or under it), a schedule that names one sheet on every line, a list
        for marks in ([("Q-200.00", 1010, 560, 9), ("2", 1000, 560, 9)], [("Q-200.00", 1010, 560, 9), ("7C", 1024, 571, 9)],
                      [("Q-200.00", 1010, 520 + 30 * k, 9) for k in range(4)], [(f"Q-20{k}.00", 1010, 520 + 12 * k, 9) for k in range(4)]):
            self.assertEqual(self.one(drawing() + right("Q-101.00") + marks), ("Q-101.00", None), marks)

    def test_a_turned_page(self):
        for rotate in (90, 180, 270):
            with self.subTest(rotate=rotate):
                self.assertEqual(stored([drawing() + right("Q-101.00", size=12) + beside("Q-301.00", 20)], model="", rotate=rotate)[0]["sheet_number"], "Q-101.00")


class ANumberThatMayBeAnotherSheetsIsNotSure(unittest.TestCase):
    """The number a page is stored under may stay as it was, but never as sure, where something says that it may be wrong."""
    UNKNOWN = ("A101", "A1.01", "A-1", "A-101.1", "1/A-101")

    def none_sure(self, items, own):
        for says in ("", own, "Q-301.00"):
            n, why = shown([items], [says])[0]
            self.assertTrue(why or not n or n == own, (own, says, n))

    def test_beside_another_sheets_number_it_is_not_that_one(self):
        for own in self.UNKNOWN:
            for size in (9, 14, 26):
                for other in (12, 20, 30):
                    for caption in ("", "REFERENCE SHEET:", "KEY PLAN"):
                        with self.subTest(own=own, size=size, other=other, caption=caption):
                            self.none_sure(drawing() + right(own, size=size) + beside("Q-301.00", other, caption), own)

    def test_a_detail_or_a_point_is_not_cut_off_in_silence(self):
        for own in ("A-101.1", "1/A-101"):
            for left_too in ([], left_marks()):
                self.none_sure(drawing() + left_too + right(own), own)

    def test_words_that_name_another_sheet(self):
        for word in ("REVISES SHEET", "AMENDS", "ISSUED WITH", "ISSUED TOGETHER WITH", "SUPPLEMENTS", "READ WITH", "IN CONJUNCTION WITH", "ADDENDUM TO", "MODIFIES", "CORRECTS",
                     "CLARIFIES", "CANCELS", "WITHDRAWS", "IN LIEU OF", "INSTEAD OF", "PART OF", "COORDINATE WITH", "NEXT SHEET", "OLD DWG", "ORIGINALLY"):
            for items in (right("") + [(f"{word} Q-301.00", 1050, 560, 26)], right("SK-101", size=12) + beside("Q-301.00", 20, word + ":")):
                with self.subTest(word=word, items=len(items)):
                    self.none_sure(drawing() + items, "SK-101")

    def test_a_number_drawn_as_lines_beside_another_sheets(self):
        file = [drawing() + right(f"Q-10{k}.00") for k in range(1, 6)]
        lines = drawing() + right("")
        got = shown(file[:2] + [lines + [("Q-301.00", 1050, 765, 26)]] + file[3:])
        self.assertEqual([bool(w) for _n, w in got], [False, False, True, False, False])     # Q-301.00 between Q-102.00 and Q-104.00
        got = shown(file + [lines + [("S-106.00", 1050, 765, 26)]])
        self.assertEqual([bool(w) for _n, w in got], [False] * 5 + [True])                    # an S sheet among the Q sheets of the file

    def test_numbers_in_order_and_the_sheets_every_file_has_are_sure(self):
        for file in (["T-001.00", "Z-001.00", "A-100.00", "A-101.00", "A-102.00", "A-200.00", "A-400.00"], ["Q-101.00", "Q-102.00", "Q-104.00", "Q-103.00"],
                     ["Q-300.00", "Q-100.00", "Q-200.00"], ["G-001.00", "Q-101.00", "Q-102.00", "Q-103.00"], ["A-101.00", "M-101.00", "P-101.00", "S-101.00"]):
            got = shown([drawing() + right(n) for n in file])
            if file[2] == "Q-104.00":                                                         # two sheets the wrong way round: one of them may be wrong
                self.assertEqual([n for n, _w in got], file)
                continue
            self.assertEqual(got, [(n, None) for n in file])

    def test_a_small_mark_beside_a_proven_number_says_nothing(self):
        four = [drawing() + right(f"Q-10{k}.00") for k in range(1, 5)]
        for mark, size in (("R-2", 9), ("W15", 9), ("ZR 23-22", 8), ("BC 1006.2.1", 8)):
            got = shown([p + [(mark, 1050, 560, size)] for p in four])
            self.assertEqual(got, [(f"Q-10{k}.00", None) for k in range(1, 5)], mark)

    def test_no_made_up_file_states_another_sheets_number_as_sure(self):
        empty = pt.fields_from_layout({"text": "", "width": W, "height": H, "tables": [], "blocks": [], "page_number": 1}, frozenset(), pt.SEED_TAGS)
        wrong = sure = pages_read = 0
        for seed in range(400):
            pages, owns = NeverWrongWhereItWasRight().file(random.Random(seed))
            with mock.patch.object(pt, "fields_from_layout", lambda *a, **k: copy.deepcopy(empty)):
                got = shown(pages, (owns, [""] * len(pages))[seed % 2])
            for items, own, (n, why) in zip(pages, owns, got):
                if n and any(str(t[0]).endswith(own) for t in items):
                    pages_read += 1
                    right_one = n == own or pt._same_sheet(pt.one_trade(n), pt.one_trade(own))
                    sure += right_one and not why
                    wrong += not right_one and not why
        # what is left: the page's own number is smaller than its running text, or no larger than it and of an unknown shape
        self.assertLessEqual(wrong, 0.005 * pages_read, (wrong, pages_read))
        self.assertGreater(sure, 200)


class NeverWrongWhereItWasRight(unittest.TestCase):
    """Made-up files with references, copied title blocks, numbers of another look, and pages that want one number: whatever a page
    was stored under before a number could be proven, where that was right it is right still."""
    SHAPES = (lambda r, p: f"{p}{r.randint(100, 999)}", lambda r, p: f"{p}{r.randint(1, 9)}.{r.randint(1, 20):02d}", lambda r, p: f"{p}-{r.randint(1, 99)}",
              lambda r, p: f"{p}-{r.randint(100, 999)}.{r.randint(1, 9)}", lambda r, p: f"{p}-{r.randint(1000, 1999)}", lambda r, p: f"SK-{r.randint(1, 30)}",
              lambda r, p: f"{r.randint(1, 3)}/{p}-{r.randint(100, 999)}")
    WORDS = ("REFERENCE SHEET:", "SEE", "SUPERSEDES DWG:", "REPLACES", "MATCH LINE", "CONT. ON", "KEY PLAN", "", "", "")

    def file(self, r):
        p, base = r.choice("ABMPS"), r.uniform(9, 40)
        known = [f"{p}-{n}.0{r.randint(0, 1)}" for n in r.sample(range(100, 400), 6)]
        block = r.choice((right, bottom, left))
        pages, owns = [], []
        for k in range(r.randint(1, 6)):
            own = known[k] if r.random() < 0.8 else r.choice(self.SHAPES)(r, p)
            size = base * (r.uniform(0.95, 1.05) if r.random() < 0.8 else r.uniform(0.3, 1))
            here = block if r.random() < 0.9 else r.choice((right, bottom, left))
            items = drawing() + here("" if r.random() < 0.1 else r.choice(("", "", "SHEET NO. ")) + own, size)
            for _n in range(r.choice((0, 0, 1, 1, 2, 3))):
                other = r.choice(known + [f"{p}-{r.randint(400, 499)}.00", own.split(".")[0] + ".07", r.choice(self.SHAPES)(r, p)])
                s, word = base * r.uniform(0.3, 2.4), r.choice(self.WORDS)
                x, y = {right: (1050, r.uniform(200, 740)), left: (30, r.uniform(200, 740)), bottom: (r.uniform(60, 1000), 750)}[here]
                items += beside(other, s, word, x, y) if r.random() < 0.7 else [((word + " " + other).strip(), x, y, s)]
            if r.random() < 0.2:
                items += r.choice([b for b in (right, left) if b is not here])(r.choice(known), base * r.uniform(0.4, 2.2))
            if r.random() < 0.4:
                items += left_marks()
            pages.append(items)
            owns.append(own)
        return pages, owns

    def test_it_holds_for_every_one(self):
        same = lambda a, b: bool(a) and pt._same_sheet(pt.one_trade(a), pt.one_trade(b))  # noqa: E731
        empty = pt.fields_from_layout({"text": "", "width": W, "height": H, "tables": [], "blocks": [], "page_number": 1}, frozenset(), pt.SEED_TAGS)
        better = silent = 0
        for seed in range(1500):
            r = random.Random(seed)
            pages, owns = self.file(r)
            others = [r.choice([o["n"] for o in pt.printed_numbers(_page(p))["numbers"]] or [""]) for p in pages]
            for says in ([""] * len(pages), (owns, others)[seed % 2]):
                with mock.patch.object(pt, "fields_from_layout", lambda *a, **k: copy.deepcopy(empty)):     # what else is on the page
                    was, now = shown(pages, says, rule=False), shown(pages, says)
                for k, own in enumerate(owns):
                    if same(was[k][0], own):
                        self.assertTrue(same(now[k][0], own), (seed, k, says[k], own, was[k], now[k]))
                    elif same(now[k][0], own):
                        better += 1
                    elif now[k][0] and now[k][0] != was[k][0] and pt._OWN_LINE.fullmatch(own) and any(t[0].endswith(own) for t in pages[k]):
                        silent += not now[k][1]             # another wrong number than before, and nothing says that it is not sure
        self.assertGreater(better, 100)
        self.assertEqual(silent, 0)


if __name__ == "__main__":
    unittest.main()
