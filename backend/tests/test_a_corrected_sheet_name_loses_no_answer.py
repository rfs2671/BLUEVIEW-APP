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
from lib import plan_answers, plan_text  # noqa: E402

TEXT = "THIRD FLOOR PLAN KITCHEN BEDROOM " * 12
LAYOUT = {"text": TEXT, "width": 1224.0, "height": 792.0, "blocks": [], "tables": [], "page_number": 2}
SPOT = {"_id": "g", "project_id": "p1", "sheet_number": "Q-300.00"}


def read(stored=None, answers=(), printed="Q-101.00", says="Q-300.00", scan=False, broken=False):
    """The page's row after it is read: `says` is what is read without the title block's own number."""
    db = _Db()
    if stored:
        db.document_page_index.rows.append(dict({"_id": "r", "file_id": "f1", "page_number": 2, "file_hash": "h", "index_version": 3,
                                                 "page_complete": True, "sheet_number": says}, **stored))
    for name, doc in answers:
        getattr(db, name).rows.append(doc)
    if broken:
        class Down:
            def find(self, *a, **k):
                raise RuntimeError("down")
        db._c["plan_room_answers"] = Down()

    def result(number, **more):
        return {"fields": dict(plan_extract.EMPTY_FIELDS, sheet_number=number, sheet_title="THIRD FLOOR PLAN", **more),
                "flags": {}, "number_flags": [], "raw_vlm": {}, "prompt_text_chars": 0, "prompt_text_truncated": False}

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
            sheet_read=None if scan else {"number": "Q-101.00", "printed": printed, "title_block": None, "caption": [], "drawing_list": None}))
    return next(r for r in db.document_page_index.rows if r["page_number"] == 2)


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


if __name__ == "__main__":
    unittest.main()
