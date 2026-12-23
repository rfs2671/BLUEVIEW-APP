"""A FAILED UPLOAD OR READ SAYS SO.

A locked or damaged PDF said "uploaded successfully", then failed in the queue
with "page count is 0" where nobody looks; a reading over no usable page ended
"ok" and the screen said "Drawings read on <date>".

Run alone: python -m pytest tests/test_beta_plan_files_read_state.py
"""
import asyncio
import unittest
from unittest.mock import patch

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from beta_files_harness import CO, Harness, ObjectId, pdf, server  # noqa: E402

LOCKED = "Could not be read: it is locked with a password"
DAMAGED = "Could not be read: the file is damaged"


def states(h, who="admin"):
    r = h.send(who, "GET", "drawing-files-status")
    assert r.status_code == 200, r.text
    return {f["name"]: f for f in r.json()["files"]}


def read_pages(h, file_id, n, **extra):
    """Index rows for one file, as the indexer writes them."""
    for i in range(n):
        h.db.document_page_index.docs.append({
            "_id": ObjectId(), "project_id": h.pid, "company_id": CO, "file_id": str(file_id),
            "page_number": i + 1, "sheet_number": f"A-10{i}.00", **extra})


async def _run_pass(h):
    out = await server.run_plan_glyph_pass(h.pid, current_user=h.users["admin"] | {"id": "u"})
    for _ in range(600):
        if h.pid not in server._GLYPH_PASS_RUNNING:
            break
        await asyncio.sleep(0.05)
    return out


def run_pass(h):
    server._GLYPH_PASS_PROGRESS.pop(h.pid, None)
    with h.patched():
        return asyncio.run(_run_pass(h))


class TheUploadSaysWhatIsWrong(unittest.TestCase):

    def test_a_locked_file(self):
        h = Harness()
        r = h.upload("locked.pdf", pdf(1, password="secret"))
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["read"]["label"], LOCKED)
        self.assertIn("without a password", r.json()["read"]["next_step"])
        self.assertEqual(states(h)["locked.pdf"]["label"], LOCKED)

    def test_a_damaged_file_is_said_once_the_indexer_has_tried(self):
        h = Harness()
        r = h.upload("broken.pdf", b"%PDF-1.4 not really a pdf")
        self.assertEqual(r.json()["read"]["label"], "Not read yet")
        with h.patched(), patch.object(server, "QWEN_API_KEY", "k"):
            asyncio.run(server._index_pdf_file(h.pid, CO, dict(h.db.project_files.docs[0])))
        self.assertEqual(states(h)["broken.pdf"]["label"], DAMAGED)

    def test_a_file_synced_from_dropbox(self):
        h = Harness()
        h.dropbox = {"/Job/locked.pdf": pdf(1, password="x")}
        h.sync()
        got = states(h)["locked.pdf"]
        self.assertEqual(got["label"], LOCKED)
        self.assertIn("Dropbox", got["next_step"])

    def test_a_good_file_is_reading_and_then_read(self):
        h = Harness()
        r = h.upload("good.pdf", pdf(2))
        fid = r.json()["id"]
        h.db[server.PLAN_INDEX_JOBS].docs.append({"_id": fid, "project_id": h.pid, "status": "running"})
        self.assertEqual(states(h)["good.pdf"]["label"], "Reading")
        h.db[server.PLAN_INDEX_JOBS].docs[0]["status"] = "done"
        read_pages(h, fid, 2)
        self.assertEqual(states(h)["good.pdf"]["label"], "Read, 2 pages")

    def test_a_job_that_failed_before_this_change(self):
        h = Harness()
        fid = h.upload("old.pdf", pdf(1)).json()["id"]
        h.db[server.PLAN_INDEX_JOBS].docs.append(
            {"_id": fid, "project_id": h.pid, "status": "failed", "error": "page count is 0"})
        got = states(h)["old.pdf"]
        self.assertEqual(got["state"], "failed")
        self.assertIn("Could not be read", got["label"])

    def test_the_indexer_records_why(self):
        h = Harness()
        h.dropbox = {"/Job/locked.pdf": pdf(1, password="x")}
        h.sync()
        row = h.db.project_files.docs[0]
        row.pop("read_problem", None)          # a row written before this change
        with h.patched(), patch.object(server, "QWEN_API_KEY", "k"):
            asyncio.run(server._index_pdf_file(h.pid, CO, dict(row)))
        self.assertEqual(states(h)["locked.pdf"]["label"], LOCKED)

    def test_plan_tools_access_only(self):
        h = Harness()
        self.assertEqual(h.send("pm_assigned", "GET", "drawing-files-status").status_code, 200)
        for who in ("superintendent", "cp"):
            self.assertEqual(h.send(who, "GET", "drawing-files-status").status_code, 403, who)


class AReadingWithNothingToReadIsNotARead(unittest.TestCase):

    def _project_with_one_locked_file(self):
        h = Harness()
        h.upload("locked.pdf", pdf(1, password="x"))
        return h

    def test_it_is_refused_with_the_reason(self):
        h = self._project_with_one_locked_file()
        out = run_pass(h)
        self.assertFalse(out["started"], out)
        self.assertIn("locked with a password", out["reason"])
        got = h.send("admin", "GET", "plan-glyphs/status").json()
        self.assertNotEqual((got["last_result"] or {}).get("result"), "ok")
        self.assertTrue(got["no_usable_pages"])

    def test_with_no_file_at_all_it_does_not_end_ok(self):
        h = Harness()
        run_pass(h)
        got = h.send("admin", "GET", "plan-glyphs/status").json()
        self.assertNotEqual((got["last_result"] or {}).get("result"), "ok", got["last_result"])

    def test_a_partly_failed_set_says_how_many(self):
        h = self._project_with_one_locked_file()
        fid = h.upload("good.pdf", pdf(1)).json()["id"]
        read_pages(h, fid, 1)
        got = h.send("admin", "GET", "drawing-files-status").json()
        self.assertEqual(got["failed_count"], 1)


if __name__ == "__main__":
    unittest.main()
