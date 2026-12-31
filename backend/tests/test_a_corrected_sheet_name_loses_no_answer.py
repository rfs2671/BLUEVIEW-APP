"""A page read again takes the number its title block prints only while nobody has answered anything on the job: a person's
answers are found by the sheet's name. A page read for the first time, or of new content, takes it always."""
import asyncio
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_plan_index_v3 import _Db, plan_extract, server  # noqa: E402
from lib import plan_answers, plan_set_health, plan_text  # noqa: E402

TEXT = "THIRD FLOOR PLAN KITCHEN BEDROOM " * 12
LAYOUT = {"text": TEXT, "width": 1224.0, "height": 792.0, "blocks": [], "tables": [], "page_number": 2}
SPOT = {"_id": "g", "project_id": "p1", "sheet_number": "Q-300.00"}


def read(stored=None, answers=(), printed="Q-101.00", says="Q-300.00", scan=False, broken=False, copies=(), flags=(), read_as=None):
    """The page's row after it is read: `says` is what is read without the title block's own number."""
    db = _Db()
    if stored:
        db.document_page_index.rows.append(dict({"_id": "r", "file_id": "f1", "page_number": 2, "file_hash": "h", "index_version": 3,
                                                 "page_complete": True, "sheet_number": says}, **stored))
    for c in copies:
        db.document_page_index.rows.append(dict({"_id": "c", "project_id": "p1", "file_id": "f0", "page_number": 2, "file_hash": "h", "index_version": 3,
                                                 "page_complete": True, "sheet_number": says}, **c))
    for name, doc in answers:
        getattr(db, name).rows.append(doc)
    if broken:
        class Down:
            def find(self, *a, **k):
                raise RuntimeError("down")
        db._c["plan_room_answers"] = Down()

    def result(number, **more):
        return {"fields": dict(plan_extract.EMPTY_FIELDS, sheet_number=number, sheet_title="THIRD FLOOR PLAN", **more),
                "flags": {"title_block": list(flags)}, "number_flags": [], "raw_vlm": {}, "prompt_text_chars": 0, "prompt_text_truncated": False}

    async def vector(**kw):
        return result(kw.get("printed") or says)

    async def picture(**kw):
        return result(None, sheet_number_misread=says)

    async def noop(*a, **k):
        return "key"

    async def ocr(*a, **k):
        return "", None
    with mock.patch.object(server, "db", db), mock.patch.object(server.plan_extract, "extract_vector_page", vector), \
            mock.patch.object(server.plan_extract, "extract_page", picture), mock.patch.object(server, "_ocr_page_text", ocr), \
            mock.patch.object(server, "_upload_page_jpeg_to_r2", noop), mock.patch.object(server, "_upload_page_thumb_to_r2", noop), \
            mock.patch.object(server, "_upload_page_base_to_r2", noop), mock.patch.object(server, "_generate_embedding", noop), \
            mock.patch.object(server, "record_vision_call", noop):
        asyncio.run(server._index_single_page(
            project_id="p1", company_id="c1", file_id="f1", file_name="Q.pdf", file_hash="h", page_number=2, discipline="AR",
            page_text="" if scan else TEXT, page_image_bytes=b"jpeg", layout=None if scan else dict(LAYOUT),
            sheet_read=None if scan else {"number": "Q-101.00", "printed": printed, "title_block": None, "caption": [], "drawing_list": None,
                                          **({"not_sure": read_as} if read_as else {})}))
    return next(r for r in db.document_page_index.rows if r["page_number"] == 2 and r["file_id"] == "f1")


class TheName(unittest.TestCase):
    def test_a_page_read_for_the_first_time_or_of_new_content_takes_the_printed_number(self):
        said = [("plan_room_answers", {"_id": "a", "project_id": "p1", "answer": "yes"})]
        self.assertEqual(read()["sheet_number"], "Q-101.00")
        self.assertEqual(read(answers=said)["sheet_number"], "Q-101.00")
        self.assertEqual(read({"file_hash": "older"}, said)["sheet_number"], "Q-101.00")

    def test_the_same_page_read_again_takes_it_when_nobody_has_answered(self):
        self.assertEqual(read({"revision": "1"})["sheet_number"], "Q-101.00")
        asked = [("plan_spot_questions", dict(SPOT, spots=[{"id": "s", "answer": None}])), ("plan_room_answers", {"_id": "b", "project_id": "other"})]
        self.assertEqual(read({"revision": "1"}, asked)["sheet_number"], "Q-101.00")

    def test_and_keeps_its_name_under_any_answer(self):
        answers = [(c, {"_id": "a", "project_id": "p1", "answer": "no", "sheet": "Q-300.00"}) for c in plan_answers.FOUND_BY_SHEET]
        answers.append(("plan_spot_questions", dict(SPOT, spots=[{"id": "s", "answer": "yes"}])))
        answers.append(("plan_sheet_checks", dict(SPOT, completeness={"answer": "yes"})))
        answers.append(("plan_spot_questions", dict(SPOT, earlier_spots=[{"id": "s", "answered_by_name": "A PERSON"}])))
        for one in answers:
            with self.subTest(collection=one[0]):
                self.assertEqual(read({"revision": "1"}, [one])["sheet_number"], "Q-300.00")

    def test_the_same_pdf_loaded_again_as_another_file_keeps_the_name_too(self):
        said = [("plan_room_answers", {"_id": "a", "project_id": "p1", "answer": "yes", "sheet": "Q-300.00"})]
        self.assertEqual(read(copies=[{}], answers=said)["sheet_number"], "Q-300.00")
        self.assertEqual(read(copies=[{}], answers=said, scan=True, says="3 OF 3")["sheet_number"], "3 OF 3")
        for copies, answers in (([{}], ()), ([{"page_number": 3}], said), ([{"file_hash": "other"}], said), ([{"project_id": "p2"}], said)):
            self.assertEqual(read(copies=copies, answers=answers)["sheet_number"], "Q-101.00", copies)
        # of several copies the one in use, not one that a later file replaced
        two = [{"_id": "c1", "file_id": "f7", "sheet_number": "Q-200.00", "superseded_by": "f0"}, {}]
        self.assertEqual(read(copies=two, answers=said)["sheet_number"], "Q-300.00")

    def test_what_a_failed_reading_leaves(self):
        said = [("plan_room_answers", {"_id": "a", "project_id": "p1", "answer": "yes", "sheet": "Q-300.00"})]
        # a page that was never read leaves a row with no number: the page takes its own
        self.assertEqual(read({"index_version": None, "sheet_number": None}, said)["sheet_number"], "Q-101.00")
        # a row that lost its reading and kept its name: that name is what the answers know
        self.assertEqual(read({"index_version": None}, said)["sheet_number"], "Q-300.00")
        # a first reading that failed under its own name, of a PDF that was read before under another
        self.assertEqual(read({"index_version": None, "sheet_number": "Q-101.00"}, said, copies=[{}])["sheet_number"], "Q-300.00")

    def test_a_kept_name_is_kept_whatever_else_is_read_and_is_said_not_to_be_sure(self):
        said = [("plan_room_answers", {"_id": "a", "project_id": "p1", "answer": "yes", "sheet": "Q-300.00"})]
        row = read({"revision": "1", "sheet_number": "Q-300.00"}, said, says="Q-777.00")
        self.assertEqual((row["sheet_number"], row["sheet_number_sure"]), ("Q-300.00", False))
        self.assertEqual(plan_set_health.not_sure_numbers("filed", [row])[0]["detail"],
                         "Q.pdf p2 is shown as Q-300.00, and that is not sure: its title block prints Q-101.00")
        self.assertIsNone(read({"revision": "1", "sheet_number": "Q-101.00"}, said)["sheet_number_sure"])

    def test_a_number_that_something_stands_in_the_way_of_is_not_sure(self):
        self.assertIsNone(read()["sheet_number_sure"])
        for more in ({"printed": None, "read_as": plan_text.SEVERAL_NUMBERS}, {"flags": ["sheet_number_not_sure"]}):
            row = read(**more)
            self.assertIs(row["sheet_number_sure"], False, more)
            self.assertIn("several sheet numbers", plan_set_health.not_sure_numbers("filed", [row])[0]["detail"])

    def test_answers_that_cannot_be_looked_up_count_as_given(self):
        self.assertEqual(read({"revision": "1"}, broken=True)["sheet_number"], "Q-300.00")

    def test_every_collection_of_answers_is_looked_at(self):
        src = "\n".join(p.read_text(encoding="utf-8") for p in (Path(server.__file__).parent / "lib").glob("plan_*.py"))
        named = set(re.findall(r'"(plan_\w+_answers)"', src))
        self.assertEqual(named - set(plan_answers.FOUND_BY_SHEET), set())
        self.assertLessEqual(set(plan_answers.ANSWER_COLLECTIONS), set(plan_answers.FOUND_BY_SHEET))

    def test_a_scan_read_as_3_of_3_has_no_number_and_is_still_no_drawing(self):
        row = read(says="3 OF 3", scan=True)
        self.assertIsNone(row["sheet_number"])
        self.assertEqual((row["sheet_number_misread"], row["is_document"]), ("3 OF 3", True))
        said = [("plan_room_answers", {"_id": "a", "project_id": "p1", "answer": "yes"})]
        self.assertEqual(read({"revision": "1"}, said, says="3 OF 3", scan=True)["sheet_number"], "3 OF 3")
        self.assertIsNone(read({"revision": "1"}, says="3 OF 3", scan=True)["sheet_number"])


class TwoTradesOnOneSheet(unittest.TestCase):
    """"SP/SD-002.00" printed in the title block is the sheet other pages, people and earlier issues call SD-002."""

    def test_the_same_sheet_is_found_under_every_writing(self):
        def meant(asked, stored, dash="-"):
            return bool(re.match("^" + plan_text.sheet_pattern(asked, dash) + r"(\.\d+)?$", stored, re.I))
        for asked in ("SD-002", "SP-002", "SP/SD-002", "sp/sd-002"):
            self.assertTrue(meant(asked, "SP/SD-002.00"), asked)
        self.assertTrue(meant("SP/SD-002", "SD-002.00") and meant("A-101", "A101", "-?") and meant("A-101", "A-101.00"))
        for asked, stored in (("SD-002", "SP/SD-003.00"), ("SD-00", "SP/SD-002.00"), ("A-101", "AA-101"), ("P-002", "SP/SD-002.00"), ("A.0.1", "A-0.1")):
            self.assertFalse(meant(asked, stored), (asked, stored))
        self.assertEqual([plan_text.one_trade(n) for n in ("SP/SD-002.00", "A/S-101", "A-101.00", None)], ["SD-002.00", "A/S-101", "A-101.00", ""])

    def test_a_new_issue_still_replaces_the_one_stored_under_the_short_name(self):
        rows = [{"_id": f + str(i), "file_id": f, "file_hash": f, "page_number": i, "sheet_number": n}
                for f, ns in (("old", ("SD-002.00", "SD-003.00")), ("new", ("SP/SD-002.00", "SP/SD-003.00"))) for i, n in enumerate(ns, 1)]
        files = [{"_id": "old", "name": "SP - 1.2.26.pdf"}, {"_id": "new", "name": "SP - 3.4.26.pdf"}]
        self.assertEqual(server._supersession_winners(rows, files), {"old1": "new", "old2": "new"})


class TwoPlansOfOneFloor(unittest.TestCase):
    """A new issue replaces a sheet by its number. Where the older page is stored under a number that is not its own, both plans of
    the floor stay in use: the app says so, and never counts one of them in silence."""
    FLOORS = ("FIRST FLOOR PLAN", "SECOND FLOOR PLAN", "THIRD FLOOR PLAN", "SECTIONS")

    def pages(self, f, numbers, **more):
        return [dict({"_id": f"{f}{i}", "file_id": f, "file_name": f"{f}.pdf", "page_number": i, "sheet_number": n, "sheet_title": t, "discipline": "AR"}, **more)
                for i, (n, t) in enumerate(zip(numbers, self.FLOORS), 1)]

    def said(self, *files):
        return plan_set_health.floors_on_two_plans([("filed", [p for f in files for p in f])])

    def test_older_pages_that_share_one_number(self):
        old, new = self.pages("old", ["Q-300.00"] * 4), self.pages("new", ["Q-101.00", "Q-102.00"])
        rows, files = old + new, [{"_id": "old", "name": "AR - 1.2.26.pdf"}, {"_id": "new", "name": "AR - 3.4.26.pdf"}]
        self.assertEqual(server._supersession_winners(rows, files), {})                     # that is how both stay in use
        got = self.said(old, new)
        self.assertEqual([i["floors"] for i in got], [["1"], ["2"]])
        self.assertEqual(got[0]["detail"], "Two plans of floor 1 are in use, and it is not sure which one counts: Q-300.00 (old.pdf p1) and "
                                           "Q-101.00 (new.pdf p1). Is the older one replaced?")
        # it is among the lines of the takeoff and of the lists, and among what the assistant is told
        lines = plan_set_health.grouped(plan_set_health.unread_list(plan_set_health.title_items(rows, [("filed", rows)])))
        self.assertEqual([g["why"] for g in lines if g["step"] == "twice"], [i["detail"] for i in got])
        told = [i["detail"] for i in server._glyph_set_health([("filed", rows)], [], [], {}) if i["kind"] == plan_set_health.TWO_PLANS_OF_A_FLOOR]
        self.assertEqual(told, [i["detail"] for i in got])

    def test_a_number_that_is_not_sure_or_is_none(self):
        new = self.pages("new", ["Q-101.00"])
        self.assertEqual(len(self.said(self.pages("old", ["Q-300.00"], sheet_number_sure=False), new)), 1)
        self.assertEqual(len(self.said(self.pages("old", [None]), new)), 1)

    def test_nothing_is_said_of_plans_that_are_two(self):
        new = self.pages("new", ["Q-101.00", "Q-102.00"])
        self.assertEqual(self.said(self.pages("old", ["Q-111.00", "Q-112.00"]), new), [])                           # both are sure of their numbers
        self.assertEqual(self.said(self.pages("old", ["Q-300.00"] * 4, discipline="PL"), new), [])                  # another trade's
        self.assertEqual(self.said(self.pages("one", ["Q-300.00"] * 4) + [dict(p, file_id="one") for p in new]), [])  # one file
        roof = [dict(p, sheet_title="ROOF PLAN") for p in self.pages("old", ["Q-300.00"] * 2)]
        self.assertEqual(self.said(roof, new), [])

    def asked(self, old, new):
        one = [dict(p, sheet_title=t) for p, t in zip(self.pages("old", ["Q-300.00"]) + self.pages("new", ["Q-101.00"], sheet_number_sure=False), (old, new))]
        return len(self.said(one[:1], one[1:]))

    def test_plans_that_belong_together_are_not_asked_about(self):
        for old, new in (("FIRST FLOOR PLAN - EAST", "FIRST FLOOR PLAN - WEST"), ("BUILDING A FIRST FLOOR PLAN", "BUILDING B FIRST FLOOR PLAN"),
                         ("FIRST FLOOR PARTITION PLAN", "FIRST FLOOR PLAN"), ("FIRST FLOOR DIMENSION PLAN", "FIRST FLOOR PLAN"),
                         ("FIRST FLOOR SIGNAGE PLAN", "FIRST FLOOR PLAN"), ("FIRST FLOOR SLAB EDGE PLAN", "FIRST FLOOR PLAN"),
                         ("PARTIAL FIRST FLOOR PLAN", "FIRST FLOOR PLAN"), ("FIRST FLOOR PLAN PART 1", "FIRST FLOOR PLAN PART 2"),
                         ("FIRST FLOOR PLAN - SITE 1", "FIRST FLOOR PLAN - SITE 2"), ("FIRST FLOOR PLAN", "SECOND FLOOR PLAN"),
                         ("2ND FLOOR PLAN", "2ND-5TH FLOOR PLAN"), ("PROPOSED 1ST FLOOR PLAN", "EXISTING 1ST FLOOR PLAN"), ("1ST FLOOR DUCTWORK PLAN", "1ST FLOOR PIPING PLAN"),
                         ("1ST FLOOR MECHANICAL PLAN", "1ST FLOOR MECHANICAL PIPING PLAN"), ("1ST FLOOR SANITARY PLAN", "1ST FLOOR WATER AND GAS PLAN"),
                         ("1ST FLOOR MECHANICAL PLAN", "1ST FLOOR PLUMBING PLAN"), ("1ST FLOOR PLAN AREA B", "1ST FLOOR PLAN AREA C"),
                         ("1ST FLOOR PLAN A", "1ST FLOOR PLAN B"), ("1ST FLOOR - PLAN A", "1ST FLOOR PLAN"), ("1ST FLOOR PLAN 1 OF 2", "1ST FLOOR PLAN 2 OF 2"),
                         ("1ST FLOOR PLAN (1 OF 2)", "1ST FLOOR PLAN (2 OF 2)"), ("1ST FLOOR PLAN - LOT 12", "1ST FLOOR PLAN - LOT 13"),
                         ("1ST FLOOR FIRE PROTECTION PLAN", "1ST FLOOR PLAN"), ("1ST FLOOR COLOR PLAN", "1ST FLOOR PLAN"), ("1ST FLOOR AMENITY PLAN", "1ST FLOOR PLAN"),
                         ("1ST FLOOR PLAN", "1ST FLOOR REFLECTED CEILING PLAN"), ("1ST FLOOR PLAN", "ENLARGED 1ST FLOOR PLAN")):
            self.assertEqual((self.asked(old, new), self.asked(new, old)), (0, 0), (old, new))

    def test_other_words_in_a_title_do_not_hide_that_it_is_the_same_plan(self):
        for old in ("PROPOSED 1ST FLOOR PLAN", "1ST FLOOR PLAN - REVISED", "1ST FLOOR PLAN REV. 2", "FLOOR PLAN - 1ST FLOOR", "1ST FLOOR CONSTRUCTION PLAN", "1ST FL. PLAN",
                    "1ST FLOOR PLANS", "1ST FLOOR PLAN SCALE 1/4\"=1'-0\"", "1 ST FLOOR PLAN", "1ST FLOOR PLAN (ISSUED FOR PERMIT)", "1ST FLOOR ARCHITECTURAL PLAN",
                    "1ST FLOOR PLAN SHEET 2 OF 9", "1ST FLOOR PLAN A-101", "1ST FLOOR PLAN 1/4\"=1'-0\"", "1ST FLOOR PLAN - 1ST ISSUE"):
            self.assertEqual((self.asked(old, "FIRST FLOOR PLAN"), self.asked("FIRST FLOOR PLAN", old)), (1, 1), old)
        for old, new in (("2ND THRU 5TH FLOOR PLAN", "2ND-5TH FLOOR PLAN"), ("2ND TO 5TH FLOOR PLAN", "TYPICAL FLOOR PLAN (2ND-5TH)"), ("CELLAR FLOOR PLAN", "CELLAR PLAN"),
                         ("BUILDING A 1ST FLOOR PLAN", "1ST FLOOR PLAN - BLDG. A REVISED"), ("1ST FLOOR PLAN 1/4", "1ST FLOOR PLAN 1/8")):
            self.assertEqual((self.asked(old, new), self.asked(new, old)), (1, 1), (old, new))

    def test_one_plan_but_for_a_sheet_number_and_a_date_is_asked_about(self):
        for old in ("FIRST FLOOR PLAN", "1ST FLOOR PLAN", "Q-300.00 FIRST FLOOR PLAN", "FIRST FLOOR PLAN - SHEET NO. Q-300.00", "FIRST FLOOR PLAN 1/2/26",
                    "FIRST FLOOR PLAN DATED 01.02.2026", "FIRST FLOOR PLAN 2026-01-02", "FIRST FLOOR PLAN, JAN. 2, 2026", "FIRST FLOOR PLAN 2 JANUARY 2026"):
            self.assertEqual((self.asked(old, "FIRST FLOOR PLAN"), self.asked("FIRST FLOOR PLAN", old)), (1, 1), old)


if __name__ == "__main__":
    unittest.main()
