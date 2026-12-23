"""A set of scanned drawings is said to be one, up front: the pages are pictures without text."""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from bson import ObjectId  # noqa: E402

import test_wall_confirm_routes as W  # noqa: E402


def _project(sources, superseded=()):
    h = W.Harness()
    fid = ObjectId()
    h.db.project_files.docs.append({"_id": fid, "project_id": str(W.PROJ), "company_id": W.CO, "name": "A.pdf", "is_deleted": False})
    for i, s in enumerate(sources):
        h.db.document_page_index.docs.append({"_id": ObjectId(), "project_id": str(W.PROJ), "file_id": str(fid), "page_number": i + 1,
                                              "text_source": s, "superseded_by": "x" if i in superseded else None})
    return h


def _ask(h, who="admin"):
    return W.run(h.send(who, "GET", "plan-scan-check"))


class Scans(unittest.TestCase):
    def test_mostly_picture_pages_are_scans(self):
        self.assertEqual(_ask(_project(["ocr", "none", "sparse", "vector"])).json(), {"pages": 4, "scanned": 3, "scans": True})

    def test_drawings_with_text_are_not(self):
        self.assertFalse(_ask(_project(["vector", "vector", "ocr", "none"])).json()["scans"])
        self.assertFalse(_ask(_project([])).json()["scans"])                     # nothing read yet: nothing claimed

    def test_an_old_replaced_page_and_a_deleted_file_are_not_counted(self):
        h = _project(["ocr", "vector"], superseded=(0,))
        h.db.document_page_index.docs.append({"_id": ObjectId(), "project_id": str(W.PROJ), "file_id": str(ObjectId()),
                                              "page_number": 1, "text_source": "ocr"})
        self.assertEqual(_ask(h).json(), {"pages": 1, "scanned": 0, "scans": False})

    def test_a_pending_account_is_refused(self):
        self.assertEqual(_ask(_project(["ocr"]), "pending_pm").status_code, 403)


if __name__ == "__main__":
    unittest.main()
