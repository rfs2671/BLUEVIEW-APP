"""A CHANGED SET DOES NOT LEAVE OLD NUMBERS LOOKING CURRENT, AND A FILE THAT IS
LEFT OUT IS NAMED.

Run alone: python -m pytest tests/test_beta_plan_files_changed.py
"""
import asyncio
import io
import sys
import types
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import openpyxl

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from beta_files_harness import CO, Harness, ObjectId, pdf, server  # noqa: E402
from test_beta_plan_files_read_state import read_pages, run_pass

SENTENCE = "after these numbers were read. Press Update from drawings."


def a_read_project():
    """One good file, read, and a reading that finished."""
    h = Harness()
    h.dropbox = {"/Job/AR.pdf": pdf(1)}
    h.sync()
    read_pages(h, h.rows()[0]["_id"], 1)

    async def done(pid, actor=None, progress=None):
        return {"written": 0}
    with patch.object(server, "_plan_glyph_pass", done):
        out = run_pass(h)
    assert out["started"], out
    return h


def changed(h):
    r = h.send("admin", "GET", "drawing-files-status")
    assert r.status_code == 200, r.text
    return r.json()["drawings_changed"]


def workbook_text(content):
    wb = openpyxl.load_workbook(io.BytesIO(content))
    return "\n".join(str(c.value) for ws in wb.worksheets for row in ws.iter_rows() for c in row if c.value)


class TheSetChangedSinceTheReading(unittest.TestCase):

    def test_nothing_changed(self):
        h = a_read_project()
        self.assertIsNone(changed(h))
        h.sync()                     # the same bytes again
        self.assertIsNone(changed(h))

    def test_a_file_added(self):
        h = a_read_project()
        h.upload("new.pdf", pdf(1))
        got = changed(h)
        self.assertTrue(got["sentence"].startswith("The drawings changed on "), got)
        self.assertTrue(got["sentence"].endswith(SENTENCE), got)

    def test_a_file_replaced(self):
        h = a_read_project()
        h.dropbox = {"/Job/AR.pdf": pdf(2)}
        h.sync()
        self.assertIn(SENTENCE, changed(h)["sentence"])

    def test_a_file_deleted(self):
        h = a_read_project()
        h.send("admin", "DELETE", f"files/{h.rows()[0]['_id']}")
        self.assertIn("The drawings changed on ", changed(h)["sentence"])

    def test_reading_again_clears_it(self):
        h = a_read_project()
        h.upload("new.pdf", pdf(1))
        read_pages(h, h.rows()[-1]["_id"], 1)

        async def done(pid, actor=None, progress=None):
            return {"written": 0}
        with patch.object(server, "_plan_glyph_pass", done):
            run_pass(h)
        self.assertIsNone(changed(h))

    def test_a_reading_made_before_this_change(self):
        """No record of what it read: files newer than it, or rows of a file
        that is gone, say the set changed."""
        h = a_read_project()
        h.db["plan_reading_files"].docs.clear()
        self.assertIsNone(changed(h))
        h.db["plan_reading_files"].docs.clear()          # gathered once; gather again
        h.db["plan_records"].docs.append({"_id": ObjectId(), "project_id": h.pid, "record_type": "glyph",
                                          "file_id": str(ObjectId()), "created_at": datetime.now(timezone.utc)})
        self.assertIn(SENTENCE, changed(h)["sentence"])
        h.db["plan_records"].docs.clear()
        h.db["plan_reading_files"].docs.clear()          # gathered once; gather again
        h.db.project_files.docs[0]["cache_version"] = 2
        h.db.project_files.docs[0].pop("content_changed_at", None)     # a row from before it
        h.db.project_files.docs[0]["updated_at"] = datetime.now(timezone.utc) + timedelta(days=1)
        self.assertIn(SENTENCE, changed(h)["sentence"])


class EveryExportCarriesTheSentence(unittest.TestCase):

    def test_the_two_workbooks_and_the_pdf(self):
        h = a_read_project()
        h.upload("new.pdf", pdf(1))
        pages = []

        class HTML:
            def __init__(self, string):
                pages.append(string)

            def write_pdf(self):
                return b"%PDF-1.4"
        fake = types.ModuleType("weasyprint")
        fake.HTML = HTML
        for name in ("takeoff.xlsx", "plan-clash.xlsx"):
            r = h.send("admin", "GET", name)
            self.assertEqual(r.status_code, 200, f"{name}: {r.text[:300]}")
            self.assertIn(SENTENCE, workbook_text(r.content), name)
        with patch.dict(sys.modules, {"weasyprint": fake}):
            r = h.send("admin", "GET", "takeoff.pdf")
        self.assertEqual(r.status_code, 200, r.text[:300])
        self.assertIn(SENTENCE, pages[0])

    def test_an_unchanged_set_adds_nothing(self):
        h = a_read_project()
        for name in ("takeoff.xlsx", "plan-clash.xlsx"):
            self.assertNotIn(SENTENCE, workbook_text(h.send("admin", "GET", name).content))


def two_files(h, *, old_at="", new_at="", superseded=4, total=4):
    a = ObjectId()
    b = ObjectId()
    for fid, name in ((a, "Building A.pdf"), (b, "Building B.pdf")):
        h.db.project_files.docs.append({"_id": fid, "project_id": h.pid, "company_id": CO, "name": name,
                                        "r2_key": f"k/{fid}"})
    read_pages(h, a, total, title_block_addresses=[old_at] if old_at else [])
    read_pages(h, b, total, title_block_addresses=[new_at] if new_at else [])
    for r in [r for r in h.db.document_page_index.docs if r["file_id"] == str(a)][:superseded]:
        r["superseded_by"] = str(b)
    with h.patched():
        asyncio.run(server._store_drawing_summary(h.pid))
    return h


def not_used(h):
    got = h.send("admin", "GET", "drawing-files-status").json()
    return {f["name"]: f.get("not_used") for f in got["files"]}


class AFileThatIsLeftOutIsNamed(unittest.TestCase):

    def test_most_of_one_file_replaced(self):
        got = not_used(two_files(Harness()))
        self.assertIsNone(got["Building B.pdf"])
        self.assertIn('"Building A.pdf" is not used', got["Building A.pdf"])
        self.assertIn('"Building B.pdf"', got["Building A.pdf"])

    def test_a_few_revised_sheets_are_an_ordinary_revision(self):
        got = not_used(two_files(Harness(), superseded=1, total=8))
        self.assertIsNone(got["Building A.pdf"])

    def test_two_addresses_are_said_even_for_a_few_sheets(self):
        got = not_used(two_files(Harness(), superseded=1, total=8,
                                 old_at="12 ALPHA ST", new_at="840 BETA AVE"))
        self.assertIn("different addresses", got["Building A.pdf"])


if __name__ == "__main__":
    unittest.main()
