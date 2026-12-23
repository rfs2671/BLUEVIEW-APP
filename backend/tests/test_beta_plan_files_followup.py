"""SECOND ROUND, FROM REVIEW: a file read later, a Sync that works, old readings,
a status route that reads little, addresses, two syncs at once, event dates,
files gone from Dropbox, and PDFs only one reader calls damaged.

Run alone: python -m pytest tests/test_beta_plan_files_followup.py
"""
import asyncio
import os
import sys
import time
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from beta_files_harness import CO, Harness, ObjectId, pdf, server  # noqa: E402
from test_beta_plan_files_read_state import read_pages, run_pass, states  # noqa: E402
from test_beta_plan_files_changed import a_read_project, changed  # noqa: E402

from lib import drawing_files  # noqa: E402

CANT_TELL = "The app can't tell if the drawings changed since this reading."


def queued(h):
    return {j["file_name"]: j["status"] for j in h.db[server.PLAN_INDEX_JOBS].docs}


def keyed():
    return patch.object(server, "QWEN_API_KEY", "k")


async def _done(pid, actor=None, progress=None):
    return {"written": 0}


def read_now(h):
    with patch.object(server, "_plan_glyph_pass", _done):
        out = run_pass(h)
    assert out["started"], out


def broken_bucket(h):
    def nope(*a, **k):
        raise RuntimeError("bucket down")
    return patch.object(h.store, "put_object", nope)


def sync(h, **kw):
    with h.patched():
        asyncio.run(server._sync_project_to_r2(h.pid, CO, "/Job", **kw))


def build_summary(h):
    with h.patched():
        asyncio.run(server._store_drawing_summary(h.pid))


class AFileReadAfterTheReading(unittest.TestCase):

    def test_it_is_named(self):
        h = a_read_project()
        h.upload("ST.pdf", pdf(1))
        read_now(h)
        self.assertIsNone(changed(h))
        read_pages(h, h.rows()[-1]["_id"], 2)
        self.assertEqual(changed(h)["sentence"],
                         "ST.pdf was read after these numbers were made. Press Update from drawings.")

    def test_one_read_part_way_at_the_start(self):
        h = a_read_project()
        h.upload("ST.pdf", pdf(1))
        read_pages(h, h.rows()[-1]["_id"], 1)
        read_now(h)
        read_pages(h, h.rows()[-1]["_id"], 3)
        self.assertIn("ST.pdf was read after", changed(h)["sentence"])


class SyncCopiesWhatFailed(unittest.TestCase):

    def test_a_copy_that_never_stored(self):
        h = Harness()
        h.dropbox = {"/Job/AR.pdf": pdf(1)}
        with keyed():
            with broken_bucket(h):
                sync(h)
            self.assertEqual(h.rows()[0]["r2_key"], "")
            sync(h)
        self.assertEqual(h.bytes_of(h.rows()[0]), pdf(1))
        self.assertEqual(queued(h), {"AR.pdf": "queued"})

    def test_a_failed_reading_is_queued_again_by_the_button_only(self):
        h = Harness()
        h.dropbox = {"/Job/AR.pdf": pdf(1)}
        with keyed():
            sync(h)
            h.db[server.PLAN_INDEX_JOBS].docs[0]["status"] = "failed"
            sync(h)
            self.assertEqual(queued(h), {"AR.pdf": "failed"}, "an automatic sync must not pay again")
            sync(h, retry_failed=True)
        self.assertEqual(queued(h), {"AR.pdf": "queued"})

    def test_the_button_asks_for_the_retry(self):
        h = Harness()
        h.db.projects.docs[0]["dropbox_folder_path"] = "/Job"
        seen = []

        async def spy(*a, **k):
            seen.append(k)
        with patch.object(server, "_sync_project_to_r2", spy):
            r = h.send("admin", "POST", "sync-dropbox")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(seen, [{"retry_failed": True}])

    def test_the_old_object_stays_until_the_new_one_is_stored(self):
        h = Harness()
        h.dropbox = {"/Job/AR.pdf": pdf(1)}
        with keyed():
            sync(h)
            row = h.db.project_files.docs[0]
            h.store.objects = {"co-files/p/AR.pdf": pdf(1)}
            row["r2_key"] = "co-files/p/AR.pdf"
            h.db[server.PLAN_INDEX_JOBS].docs[0]["status"] = "failed"
            with broken_bucket(h):
                sync(h, retry_failed=True)
            self.assertEqual(h.rows()[0]["r2_key"], "co-files/p/AR.pdf")
            self.assertIn("co-files/p/AR.pdf", h.store.objects)
            sync(h, retry_failed=True)
        self.assertNotEqual(h.rows()[0]["r2_key"], "co-files/p/AR.pdf")
        self.assertEqual(h.bytes_of(h.rows()[0]), pdf(1))
        self.assertNotIn("co-files/p/AR.pdf", h.store.objects)

    def test_a_new_version_that_fails_to_store_keeps_the_old_one(self):
        h = Harness()
        h.dropbox = {"/Job/AR.pdf": pdf(1)}
        sync(h)
        before = dict(h.rows()[0])
        h.dropbox = {"/Job/AR.pdf": pdf(2)}
        with broken_bucket(h):
            sync(h)
        now = h.rows()[0]
        self.assertEqual((now["r2_key"], now["dropbox_content_hash"]),
                         (before["r2_key"], before["dropbox_content_hash"]))
        sync(h)
        self.assertEqual(h.bytes_of(h.rows()[0]), pdf(2))

    def test_advice_fits_the_person_reading_it(self):
        h = Harness()
        h.db.projects.docs[0]["dropbox_folder_path"] = "/Job"
        h.dropbox = {"/Job/AR.pdf": pdf(1)}
        with broken_bucket(h):
            sync(h)
        self.assertEqual(states(h, "admin")["AR.pdf"]["next_step"], "Press Sync to copy it again.")
        self.assertEqual(states(h, "pm_assigned")["AR.pdf"]["next_step"],
                         "Ask a company admin to press Sync.")
        h.db.projects.docs[0]["dropbox_folder_path"] = None
        self.assertNotIn("Sync", states(h)["AR.pdf"]["next_step"])
        h.db.projects.docs[0]["dropbox_folder_path"] = "/Job"
        h.db.project_files.docs[0]["gone_from_dropbox_at"] = datetime.now(timezone.utc)
        self.assertIn("no longer in Dropbox", states(h)["AR.pdf"]["next_step"])


def old_reading():
    """A reading made before what it read was recorded."""
    h = a_read_project()
    h.db["plan_reading_files"].docs.clear()
    return h


def deleted_after(h, file_id):
    h.db.audit_logs.docs.append({
        "_id": ObjectId(), "action": "project_file_delete", "resource_id": str(file_id),
        "details": {"project_id": h.pid}, "timestamp": datetime.now(timezone.utc) + timedelta(seconds=5)})


class AReadingMadeBeforeThisChange(unittest.TestCase):

    def test_the_first_load_says_nothing(self):
        h = old_reading()
        row = h.db.project_files.docs[0]
        row["updated_at"] = datetime.now(timezone.utc) + timedelta(days=1)      # a rename, a re-sync
        row["name"] = "renamed.pdf"
        self.assertIsNone(changed(h))

    def test_a_deleted_file_the_reading_recorded(self):
        h = old_reading()
        gone = ObjectId()
        h.db["plan_records"].docs.append({"_id": ObjectId(), "project_id": h.pid, "record_type": "area",
                                          "file_id": str(gone)})
        deleted_after(h, gone)
        self.assertIn("The drawings changed on ", changed(h)["sentence"])

    def test_a_deleted_file_nothing_recorded(self):
        h = old_reading()
        deleted_after(h, ObjectId())
        self.assertEqual(changed(h)["sentence"], CANT_TELL)


class TheDateComesFromTheEvent(unittest.TestCase):

    def test_a_replacement_is_dated_when_it_arrived(self):
        h = a_read_project()
        h.dropbox = {"/Job/AR.pdf": pdf(2)}
        h.sync()
        row = h.db.project_files.docs[0]
        row["content_changed_at"] = datetime(2027, 3, 4, 15, tzinfo=timezone.utc)
        row["updated_at"] = datetime(2027, 8, 9, 15, tzinfo=timezone.utc)
        self.assertIn("changed on Mar 4,", changed(h)["sentence"])

    def test_a_rename_in_dropbox_is_not_a_change(self):
        h = a_read_project()
        h.dropbox = {"/Job/AR renamed.pdf": pdf(1)}
        h.sync()
        self.assertIsNone(changed(h))


class AFileDeletedInDropbox(unittest.TestCase):

    def gone(self, h):
        return {f["name"]: f["gone_from_dropbox"]
                for f in h.send("admin", "GET", "dropbox-files").json()}

    def test_the_row_stays_and_says_so(self):
        h = Harness()
        h.dropbox = {"/Job/AR.pdf": pdf(1), "/Job/ST.pdf": pdf(2)}
        h.sync()
        h.dropbox = {"/Job/AR.pdf": pdf(1)}
        h.sync()
        self.assertEqual(self.gone(h), {"AR.pdf": False, "ST.pdf": True})
        h.dropbox = {"/Job/AR.pdf": pdf(1), "/Job/ST.pdf": pdf(2)}
        h.sync()
        self.assertEqual(self.gone(h), {"AR.pdf": False, "ST.pdf": False})


class TwoSyncsAtOnce(unittest.TestCase):

    def test_one_row_for_one_file(self):
        h = Harness()
        h.dropbox = {"/Job/AR.pdf": pdf(1)}
        real = h._dropbox

        async def slow(*a, **k):
            await asyncio.sleep(0.01)
            return await real(*a, **k)
        h._dropbox = slow

        async def both():
            await asyncio.gather(server._sync_project_to_r2(h.pid, CO, "/Job"),
                                 server._sync_project_to_r2(h.pid, CO, "/Job"))
        with h.patched():
            asyncio.run(both())
        self.assertEqual(len(h.rows()), 1)

    def test_listed_twice_is_said_and_one_delete_keeps_the_object(self):
        h = Harness()
        h.dropbox = {"/Job/AR.pdf": pdf(1)}
        h.sync()
        h.db.project_files.docs.append(dict(h.db.project_files.docs[0], _id=ObjectId()))
        got = h.send("admin", "GET", "dropbox-files").json()
        self.assertEqual([f["listed_twice"] for f in got], [True, True])
        h.send("admin", "DELETE", f"files/{h.rows()[1]['_id']}")
        self.assertEqual(h.bytes_of(h.rows()[0]), pdf(1))


class TheStatusRouteReadsLittle(unittest.TestCase):

    def test_five_thousand_index_rows(self):
        h = Harness()
        ids = [ObjectId() for _ in range(5)]
        for i, fid in enumerate(ids):
            h.db.project_files.docs.append({"_id": fid, "project_id": h.pid, "company_id": CO,
                                            "name": f"F{i}.pdf", "r2_key": f"k{i}"})
            read_pages(h, fid, 1000, raw_text="x" * 2000)
        build_summary(h)
        returned = {}

        def counting(coll):
            find, find_one = coll.find, coll.find_one

            def f(*a, **k):
                cur = find(*a, **k)
                returned[coll.name] = returned.get(coll.name, 0) + len(cur._docs)
                return cur

            async def one(*a, **k):
                doc = await find_one(*a, **k)
                returned[coll.name] = returned.get(coll.name, 0) + bool(doc)
                return doc
            coll.find, coll.find_one = f, one
        for name in ("project_files", "document_page_index", "plan_records", "plan_file_summaries",
                     "plan_reading_files", server.PLAN_INDEX_JOBS, "projects", "audit_logs"):
            counting(h.db[name])

        async def go():
            t = time.perf_counter()
            out = await server.get_drawing_files_status(h.pid, current_user=h.users["admin"])
            return out, time.perf_counter() - t
        with h.patched():
            out, took = asyncio.run(go())
        self.assertEqual([f["label"] for f in out["files"]], ["Read, 1000 pages"] * 5)
        self.assertEqual(returned.get("document_page_index", 0), 0)
        self.assertLess(sum(returned.values()), 30, returned)
        self.assertLess(took, 0.05)

    def test_an_indexed_file_stores_the_summary(self):
        h = Harness()
        fid = ObjectId()
        h.db.project_files.docs.append({"_id": fid, "project_id": h.pid, "company_id": CO,
                                        "name": "AR.pdf", "r2_key": "k"})

        async def indexed(project_id, company_id, rec, job=None):
            read_pages(h, fid, 3)
            return {"outcome": "done"}
        job = {"_id": str(fid), "project_id": h.pid, "attempts": 1}
        h.db[server.PLAN_INDEX_JOBS].docs.append(dict(job, status="running"))
        with h.patched(), patch.object(server, "_index_pdf_file", indexed):
            asyncio.run(server._run_plan_index_job(job, "w"))
        self.assertEqual(h.db["plan_file_summaries"].docs[0]["pages"], {str(fid): 3})


class AddressesComeFromTheTitleBlock(unittest.TestCase):

    def test_a_sole_plate_is_not_a_street(self):
        self.assertEqual(drawing_files.title_block_addresses("2 X 6 SOLE PL\n2X4 TOP PL"), [])
        self.assertEqual(drawing_files.title_block_addresses("PROJECT: 12 ALPHA STREET, BROOKLYN"),
                         ["12 ALPHA ST"])

    def pair(self, sheets, **body):
        h = Harness()
        a, b = ObjectId(), ObjectId()
        for fid, name, addr in ((a, "A.pdf", "12 ALPHA ST"), (b, "B.pdf", "840 BETA AVE")):
            h.db.project_files.docs.append({"_id": fid, "project_id": h.pid, "company_id": CO,
                                            "name": name, "r2_key": f"k/{fid}"})
            read_pages(h, fid, 8, **body)
            for r in [r for r in h.db.document_page_index.docs if r["file_id"] == str(fid)][:sheets]:
                r["title_block_addresses"] = [addr]
        h.db.document_page_index.docs[0]["superseded_by"] = str(b)
        build_summary(h)
        return states(h)["A.pdf"]["not_used"]

    def test_two_sheets_each(self):
        self.assertIn("different addresses", self.pair(2))

    def test_one_sheet_each_is_not_enough(self):
        self.assertIsNone(self.pair(1))

    def test_body_text_is_not_read(self):
        self.assertIsNone(self.pair(0, raw_text="12 ALPHA STREET 840 BETA AVENUE"))


class OnlyOneReaderCallsItDamaged(unittest.TestCase):

    def test_it_is_queued_and_the_index_decides(self):
        h = Harness()
        with keyed(), patch.object(drawing_files, "pdf_problem", lambda _d: drawing_files.DAMAGED):
            r = h.upload("old.pdf", pdf(1))
            h.dropbox = {"/Job/s.pdf": pdf(1)}
            sync(h)
        self.assertNotIn("damaged", r.json()["read"]["label"])
        self.assertEqual(states(h)["old.pdf"]["label"], "Reading")
        self.assertEqual(queued(h), {"old.pdf": "queued", "s.pdf": "queued"})


if __name__ == "__main__":
    unittest.main()
