"""Pages the app could not read are said so that somebody can act: a file where no page could be read is named; single
pages of a file that was otherwise read are listed by number; pages read from their picture (OCR) are their own group."""
import re
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from bson import ObjectId  # noqa: E402

import test_wall_confirm_routes as W  # noqa: E402

server = W.server
SOURCE = (HERE.parent / "server.py").read_text(encoding="utf-8")


def _project(files, superseded=()):
    """files: {name: [text_source per page]}. superseded: (name, page number) pairs."""
    h = W.Harness()
    for name, pages in files.items():
        fid = ObjectId()
        h.db.project_files.docs.append({"_id": fid, "project_id": str(W.PROJ), "company_id": W.CO, "name": name,
                                        "is_deleted": False, "r2_key": "k", "page_count": len(pages)})
        for n, source in enumerate(pages, 1):
            h.db.document_page_index.docs.append(
                {"_id": ObjectId(), "project_id": str(W.PROJ), "file_id": str(fid), "file_name": name, "page_number": n,
                 "text_source": source, "page_complete": True, "superseded_by": "x" if (name, n) in superseded else None})
    return h


NOTHING = {"unread_files": [], "partial": [], "stopped": [], "left_out": [], "ocr": 0, "where_ocr": []}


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
        self.assertEqual(_ask(_project({})).json(), NOTHING)

    def test_an_old_replaced_page_and_a_deleted_file_are_not_counted(self):
        h = _project({"A.pdf": ["none", "vector"]}, superseded=(("A.pdf", 1),))
        h.db.document_page_index.docs.append({"_id": ObjectId(), "project_id": str(W.PROJ), "file_id": str(ObjectId()),
                                              "file_name": "gone.pdf", "page_number": 1, "text_source": "none"})
        got = _ask(h).json()
        self.assertEqual((got["unread_files"], got["partial"]), ([], []))

    def test_a_pending_account_is_refused(self):
        self.assertEqual(_ask(_project({"A.pdf": ["vector"]}), "pending_pm").status_code, 403)


# ── every state a file can be left in ────────────────────────────────────────
READ, BEING_READ, NAMED, SILENT = "read", "being read", "named", "not a drawing"
#: job status (None: no job row) -> what a file in it is
JOB = {None: READ, "done": READ, "queued": BEING_READ, "running": BEING_READ,
       "failed": NAMED, "cancelled": NAMED, "skipped": NAMED}
#: index_status.state on the file row (None: none) -> the same, when no job is queued or running
SKIPS = {None: None, "skipped_combined_set": (NAMED, "copy_of_others"), "skipped_generated_report": (SILENT, None)}


def _file(job=None, skip=None, pages=(), page_count=4, error=None):
    """One file, its page rows (text_source each), its job row and its index status."""
    h = _project({"f.pdf": list(pages)})
    f = [d for d in h.db.project_files.docs if d["name"] == "f.pdf"][0]
    f["page_count"] = page_count
    if skip:
        f["index_status"] = {"state": skip}
    if job:
        h.db.plan_index_jobs.docs.append({"_id": str(f["_id"]), "project_id": str(W.PROJ), "status": job, "error": error})
    return _ask(h).json()


def _named(got):
    return ([("unread", n) for n in got["unread_files"]] + [("partial", p["file"]) for p in got["partial"]]
            + [("stopped", x["file"]) for x in got["stopped"]] + [("left_out", x["file"]) for x in got["left_out"]])


class EveryState(unittest.TestCase):
    def test_the_table_has_every_job_status_the_code_writes(self):
        section = SOURCE[SOURCE.index("async def _enqueue_plan_index("):SOURCE.index("def _plan_index_ready(")]
        written = set(re.findall(r'"status": "([a-z_]+)"', section))
        outcomes = re.search(r"status = outcome if outcome in \(([^)]*)\)", section).group(1)
        written |= set(re.findall(r'"([a-z_]+)"', outcomes))
        self.assertEqual(written, set(JOB) - {None})
        # and nothing outside that section writes a job another status (the daily page limit counts tries, and queues a job again)
        outside = SOURCE.replace(section, "")
        writes = [outside[m.start():m.start() + 420] for m in
                  re.finditer(r"PLAN_INDEX_JOBS\]\s*\.\s*(?:update|insert|replace|find_one_and)\w*", outside)]
        self.assertLessEqual({s for w in writes for s in re.findall(r'"\$set": \{[^}]*"status": "([a-z_]+)"', w)}, {"queued"})

    def test_the_table_has_every_skip_the_code_writes(self):
        names = set(re.findall(r'(?:state=|"state": )([A-Z_]+_SKIPPED)\b', SOURCE))
        self.assertEqual({getattr(server, n) for n in names}, set(SKIPS) - {None})

    def test_each_state_ends_as_exactly_one_thing(self):
        # nothing of the file was read, so whatever is not being read must be named
        for job, kind in JOB.items():
            for skip, forced in SKIPS.items():
                pages = ["none"] if kind == READ and not skip else []
                got = _file(job=job, skip=skip, pages=pages, page_count=1)
                want = BEING_READ if kind == BEING_READ else forced[0] if forced else NAMED
                self.assertEqual(len(_named(got)), 1 if want == NAMED else 0, (job, skip, got))
                if want == NAMED and forced:
                    self.assertEqual(got["left_out"], [{"file": "f.pdf", "why": forced[1]}], (job, skip))
                elif want == NAMED and job in ("failed", "cancelled"):
                    self.assertEqual(got["stopped"], [{"file": "f.pdf", "why": ""}], job)
                elif want == NAMED and job == "skipped":
                    self.assertEqual(got["left_out"], [{"file": "f.pdf", "why": ""}], job)

    def test_a_file_read_in_full_says_nothing(self):
        for job in (None, "done"):
            self.assertEqual(_file(job=job, pages=["vector"] * 4), NOTHING, job)

    def test_the_true_reason_when_there_is_one(self):
        for error, why in (("page count is 0", "open"), ("no R2 object for this file", "copy"), ("ValueError('x')", "")):
            self.assertEqual(_file(job="failed", error=error)["stopped"], [{"file": "f.pdf", "why": why}], error)

    def test_a_reading_that_stopped_part_way_is_named_once_and_its_pages_not_again(self):
        got = _file(job="failed", pages=["none", "ocr"])
        self.assertEqual((_named(got), got["ocr"]), ([("stopped", "f.pdf")], 0))

    def test_an_older_finished_reading_in_use_is_not_said_to_have_stopped(self):
        self.assertEqual(_file(job="failed", pages=["vector"] * 4), NOTHING)


if __name__ == "__main__":
    unittest.main()
