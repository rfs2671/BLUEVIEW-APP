"""Pages the app could not read are said so that somebody can act: a file where no page could be read is named; single
pages of a file that was otherwise read are listed by number; pages read from their picture (OCR) are their own group."""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from bson import ObjectId  # noqa: E402

import test_wall_confirm_routes as W  # noqa: E402


def _project(files, superseded=()):
    """files: {name: [text_source per page]}. superseded: (name, page number) pairs."""
    h = W.Harness()
    for name, pages in files.items():
        fid = ObjectId()
        h.db.project_files.docs.append({"_id": fid, "project_id": str(W.PROJ), "company_id": W.CO, "name": name,
                                        "is_deleted": False})
        for n, source in enumerate(pages, 1):
            h.db.document_page_index.docs.append(
                {"_id": ObjectId(), "project_id": str(W.PROJ), "file_id": str(fid), "file_name": name, "page_number": n,
                 "text_source": source, "superseded_by": "x" if (name, n) in superseded else None})
    return h


def _ask(h, who="admin"):
    return W.run(h.send(who, "GET", "plan-scan-check"))


class WhatIsSaid(unittest.TestCase):
    def test_a_file_where_no_page_could_be_read_is_named_once(self):
        got = _ask(_project({"Agreement.pdf": ["none", "sparse", "none"], "A.pdf": ["vector"]})).json()
        self.assertEqual((got["unread_files"], got["partial"]), (["Agreement.pdf"], []))

    def test_single_pages_of_a_read_file_are_listed_by_number(self):
        got = _ask(_project({"cross.pdf": ["vector", "vector", "vector", "none", "none", "sparse"]})).json()
        self.assertEqual((got["unread_files"], got["partial"]), ([], [{"file": "cross.pdf", "pages": [4, 5, 6]}]))

    def test_the_two_kinds_together_in_name_order(self):
        got = _ask(_project({"z.pdf": ["none"], "b.pdf": ["vector", "none"], "a.pdf": ["sparse", "sparse"]})).json()
        self.assertEqual(got["unread_files"], ["a.pdf", "z.pdf"])
        self.assertEqual(got["partial"], [{"file": "b.pdf", "pages": [2]}])

    def test_a_page_read_from_its_picture_is_read(self):
        got = _ask(_project({"s.pdf": ["ocr", "none"], "o.pdf": ["ocr", "ocr"]})).json()
        self.assertEqual((got["unread_files"], got["partial"]), ([], [{"file": "s.pdf", "pages": [2]}]))
        self.assertEqual(got["ocr"], 3)

    def test_ocr_pages_are_listed_when_they_are_only_some(self):
        got = _ask(_project({"s.pdf": ["ocr", "vector"]})).json()
        self.assertEqual((got["ocr"], got["where_ocr"]), (1, [{"file": "s.pdf", "pages": ["page 1"]}]))
        got = _ask(_project({"o.pdf": ["ocr", "ocr"]})).json()
        self.assertEqual((got["ocr"], got["where_ocr"]), (2, []))

    def test_nothing_read_yet_nothing_claimed(self):
        self.assertEqual(_ask(_project({})).json(), {"unread_files": [], "partial": [], "ocr": 0, "where_ocr": []})

    def test_an_old_replaced_page_and_a_deleted_file_are_not_counted(self):
        h = _project({"A.pdf": ["none", "vector"]}, superseded=(("A.pdf", 1),))
        h.db.document_page_index.docs.append({"_id": ObjectId(), "project_id": str(W.PROJ), "file_id": str(ObjectId()),
                                              "file_name": "gone.pdf", "page_number": 1, "text_source": "none"})
        got = _ask(h).json()
        self.assertEqual((got["unread_files"], got["partial"]), ([], []))

    def test_a_file_still_being_read_is_not_mentioned(self):
        for status in ("queued", "running", "failed", "cancelled", "skipped"):
            h = _project({"new.pdf": ["none"], "half.pdf": ["vector", "none", "ocr"]})
            for f in h.db.project_files.docs:
                if f["name"] in ("new.pdf", "half.pdf"):
                    h.db.plan_index_jobs.docs.append({"_id": str(f["_id"]), "project_id": str(W.PROJ), "status": status})
            self.assertEqual(_ask(h).json(), {"unread_files": [], "partial": [], "ocr": 0, "where_ocr": []}, status)

    def test_a_file_whose_reading_finished_is(self):
        h = _project({"old.pdf": ["none"]})
        for f in h.db.project_files.docs:
            h.db.plan_index_jobs.docs.append({"_id": str(f["_id"]), "project_id": str(W.PROJ), "status": "done"})
        self.assertEqual(_ask(h).json()["unread_files"], ["old.pdf"])

    def test_a_pending_account_is_refused(self):
        self.assertEqual(_ask(_project({"A.pdf": ["vector"]}), "pending_pm").status_code, 403)


if __name__ == "__main__":
    unittest.main()
