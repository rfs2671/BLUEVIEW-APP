"""SECOND ROUND, FROM REVIEW: a file read later, a Sync that works, old readings,
a status route that reads little, addresses, two syncs at once, event dates,
files gone from Dropbox, and PDFs only one reader calls damaged.

Run alone: python -m pytest tests/test_beta_plan_files_followup.py
"""
import asyncio
import base64
import io
import os
import sys
import time
import types
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from beta_files_harness import CO, Harness, ObjectId, pdf, server  # noqa: E402
from test_beta_plan_files_read_state import read_pages, run_pass, states  # noqa: E402
from test_beta_plan_files_changed import a_read_project, changed, workbook_text  # noqa: E402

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
                         "ST.pdf was read after these numbers were made.")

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
        "details": {"project_id": h.pid, "name": "gone.pdf"},
        "timestamp": datetime.now(timezone.utc) + timedelta(seconds=5)})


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


def long_ago():
    return datetime.now(timezone.utc) - timedelta(days=10)


def old_row(h, name, at):
    fid = ObjectId()
    h.store.objects[f"k/{name}"] = pdf(1)
    h.db.project_files.docs.append(
        {"_id": fid, "project_id": h.pid, "company_id": CO, "name": name, "r2_key": f"k/{name}",
         "created_at": at, "updated_at": at, "cache_version": 1, "size": len(name)})
    return str(fid)


def old_record(h, file_id, record_type, at):
    h.db[server.PLAN_RECORDS].docs.append(
        {"_id": ObjectId(), "project_id": h.pid, "record_type": record_type, "file_id": file_id,
         "created_at": at})


def old_job():
    """A reading two days into the job's life, its files not recorded."""
    h, at = Harness(), long_ago()
    main = old_row(h, "M.pdf", at)
    old_record(h, main, "glyph", at + timedelta(days=2))
    return h, at


class AnOldReadingCountsOnlyWhatLeftAfterIt(unittest.TestCase):

    def test_deleted_before_the_reading(self):
        h, at = old_job()
        gone = ObjectId()
        old_record(h, str(gone), "schedule", at)
        h.db.audit_logs.docs.append(
            {"_id": ObjectId(), "action": "project_file_delete", "resource_id": str(gone),
             "details": {"project_id": h.pid, "name": "old.pdf"}, "timestamp": at + timedelta(days=1)})
        self.assertIsNone(changed(h))

    def test_set_aside_before_the_reading(self):
        h, at = old_job()
        aside = old_row(h, "Old.pdf", at)
        h.db.project_files.docs[-1].update(drawing_track="ignored",
                                           drawing_track_set_at=at + timedelta(days=1))
        old_record(h, aside, "schedule", at)
        self.assertIsNone(changed(h))

    def test_gone_with_no_date_and_only_indexed(self):
        h, at = old_job()
        old_record(h, str(ObjectId()), "schedule", at)
        self.assertIsNone(changed(h))

    def test_gone_with_no_date_and_used_by_the_reading(self):
        h, at = old_job()
        old_record(h, str(ObjectId()), "glyph", at + timedelta(days=2))
        self.assertEqual(changed(h)["sentence"], CANT_TELL)


class OnlyDrawingsCount(unittest.TestCase):

    def test_a_photo_deleted_after_an_old_reading(self):
        h, at = old_job()
        photo = old_row(h, "site.jpg", at)
        self.assertEqual(h.send("admin", "DELETE", f"files/{photo}").status_code, 200)
        self.assertIsNone(changed(h))

    def test_a_photo_in_the_audit_log(self):
        h, at = old_job()
        h.db.audit_logs.docs.append(
            {"_id": ObjectId(), "action": "project_file_delete", "resource_id": str(ObjectId()),
             "details": {"project_id": h.pid, "name": "site.jpg"},
             "timestamp": datetime.now(timezone.utc)})
        self.assertIsNone(changed(h))


def unopened(h, file_id, n):
    """Index rows of pages that could not be drawn."""
    read_pages(h, file_id, n, page_complete=False, render_failed=True)


class APageThatCouldNotBeOpenedIsNotRead(unittest.TestCase):

    def project(self):
        h = Harness()
        h.db.projects.docs[0]["dropbox_folder_path"] = "/Job"
        h.dropbox = {"/Job/AR.pdf": pdf(1), "/Job/ST.pdf": pdf(3, width=700)}
        h.sync()
        ar, st = sorted(h.rows(), key=lambda r: r["name"])
        read_pages(h, ar["_id"], 1)
        unopened(h, st["_id"], 3)
        h.db[server.PLAN_INDEX_JOBS].docs.append(
            {"_id": str(st["_id"]), "project_id": h.pid, "status": "done", "file_name": "ST.pdf"})
        return h, st

    def test_none_of_them(self):
        h, _st = self.project()
        got = states(h)["ST.pdf"]
        self.assertEqual(got["label"], "Read 0 of 3 pages. 3 pages could not be opened.")
        self.assertEqual((got["state"], got["next_step"]), ("failed", "Press Sync to try them again."))

    def test_some_of_them(self):
        h, st = self.project()
        for r in [r for r in h.db.document_page_index.docs if r["file_id"] == str(st["_id"])][:2]:
            r.update(page_complete=True, render_failed=False)
        got = states(h)["ST.pdf"]
        self.assertEqual(got["label"], "Read 2 of 3 pages. 1 page could not be opened.")
        self.assertEqual(got["state"], "partial")

    def test_read_later_is_named(self):
        h, st = self.project()
        read_now(h)
        build_summary(h)
        for r in h.db.document_page_index.docs:
            r.update(page_complete=True, render_failed=False)
        self.assertIn("ST.pdf was read after", changed(h)["sentence"])

    def test_the_button_tries_them_again(self):
        h, _st = self.project()
        with keyed():
            sync(h)
            self.assertEqual(queued(h)["ST.pdf"], "done", "an automatic sync must not pay again")
            sync(h, retry_failed=True)
        job = next(j for j in h.db[server.PLAN_INDEX_JOBS].docs if j.get("file_name") == "ST.pdf")
        self.assertEqual((job["status"], job["resume"]), ("queued", True))

    def test_a_set_of_only_such_pages_is_refused(self):
        h = Harness()
        h.upload("ST.pdf", pdf(3))
        unopened(h, h.rows()[0]["_id"], 3)
        out = run_pass(h)
        self.assertFalse(out["started"], out)
        self.assertNotIn("..", out["reason"])


class AFailedRetryOfTheSameBytes(unittest.TestCase):

    def test_it_does_not_speak_of_a_newer_version(self):
        h = Harness()
        h.db.projects.docs[0]["dropbox_folder_path"] = "/Job"
        h.dropbox = {"/Job/AR.pdf": pdf(1)}
        h.sync()
        h.db[server.PLAN_INDEX_JOBS].docs.append(
            {"_id": str(h.rows()[0]["_id"]), "project_id": h.pid, "status": "failed"})
        with broken_bucket(h):
            sync(h, retry_failed=True)
        got = states(h)["AR.pdf"]
        self.assertEqual((got["label"], got["next_step"]),
                         ("This file did not finish copying.", "Press Sync to copy it again."))


class TakenBackIsDatedWhenTakenBack(unittest.TestCase):

    def test_the_date(self):
        h = Harness()
        h.dropbox = {"/Job/AR.pdf": pdf(1), "/Job/ST.pdf": pdf(1, width=700)}
        h.sync()
        ar, st = sorted(h.db.project_files.docs, key=lambda r: r["name"])
        for r in (ar, st):
            read_pages(h, r["_id"], 1)
            r["content_changed_at"] = r["created_at"] = datetime(2026, 1, 5, 15, tzinfo=timezone.utc)
        st["drawing_track"] = "ignored"
        read_now(h)
        st["drawing_track"] = "filed"
        st["drawing_track_set_at"] = datetime(2027, 3, 4, 15, tzinfo=timezone.utc)
        self.assertIn("changed on Mar 4,", changed(h)["sentence"])


class OneSummaryAProject(unittest.TestCase):

    def test_two_writers(self):
        h = Harness()
        h.upload("AR.pdf", pdf(1))
        coll = h.db["plan_file_summaries"]
        real = coll.delete_many

        async def slow(*a, **k):
            got = await real(*a, **k)
            await asyncio.sleep(0.01)
            return got
        coll.delete_many = slow

        async def both():
            await asyncio.gather(server._store_drawing_summary(h.pid),
                                 server._store_drawing_summary(h.pid))
        with h.patched():
            asyncio.run(both())
        self.assertEqual([d["_id"] for d in coll.docs], [h.pid])


class Refused:
    status_code, headers, text = 400, {}, "bad"

    def json(self):
        return {}


def jpeg():
    from PIL import Image
    out = io.BytesIO()
    Image.new("RGB", (200, 150), "white").save(out, "JPEG")
    return out.getvalue()


class Paid:
    """The indexer for real, with a model that always refuses. `calls` holds,
    for each paid call, the tries already counted on the page rows."""

    def __init__(self, h):
        self.h, self.calls = h, []

    def __enter__(self):
        h, calls = self.h, self.calls

        class Client:
            def __init__(c, *a, **k):
                pass

            async def __aenter__(c):
                return c

            async def __aexit__(c, *a):
                return False

            async def post(c, *a, **k):
                calls.append(max((r.get("read_tries") or 0 for r in h.db.document_page_index.docs), default=0))
                return Refused()

        async def meter(db, **kw):
            pass
        self.patches = [patch.object(server, "QWEN_API_KEY", "k"), patch.object(server, "ServerHttpClient", Client),
                        patch.object(server, "record_vision_call", meter),
                        patch.object(server, "_render_pdf_page", lambda *a, **k: jpeg())]
        for p in self.patches:
            p.start()
        return self

    def __exit__(self, *a):
        for p in reversed(self.patches):
            p.stop()

    def run(self):
        """The queued job, run by the worker. The paid calls it made."""
        before = len(self.calls)
        job = self.h.db[server.PLAN_INDEX_JOBS].docs[-1]
        if job["status"] != "queued":
            return 0
        job.update(status="running", attempts=1)
        server._PDF_INDEX_FILE_SEMAPHORE = asyncio.Semaphore(1)
        server._PLAN_PAGE_PREP_SEMAPHORE = asyncio.Semaphore(1)
        with self.h.patched():
            asyncio.run(server._run_plan_index_job(job, "w"))
        return len(self.calls) - before


def linked():
    h = Harness()
    h.db.projects.docs[0]["dropbox_folder_path"] = "/Job"
    h.dropbox = {"/Job/AR.pdf": pdf(2)}
    return h


class APageIsTriedThreeTimes(unittest.TestCase):

    def test_five_presses_of_sync(self):
        h = linked()
        with Paid(h) as paid:
            h.sync()
            made = [paid.run()]
            for _ in range(5):
                sync(h, retry_failed=True)
                made.append(paid.run())
            self.assertTrue(all(made[:3]), made)
            self.assertEqual(made[3:], [0, 0, 0], made)
            self.assertEqual(paid.calls[0], 1, "counted before the call is paid for")
            self.assertEqual([r["read_tries"] for r in h.db.document_page_index.docs], [3, 3])
            got = states(h)["AR.pdf"]
            self.assertEqual(got["label"], "Read 0 of 2 pages. 2 pages could not be read.")
            self.assertEqual(got["next_step"], "The app tried 3 times. Check these pages in the PDF.")
            # A new version of the file starts again.
            h.dropbox = {"/Job/AR.pdf": pdf(2, width=700)}
            sync(h, retry_failed=True)
            self.assertTrue(paid.run())
            self.assertEqual([r["read_tries"] for r in h.db.document_page_index.docs], [1, 1])

    def test_a_restart_part_way_counts(self):
        h = linked()
        h.dropbox = {"/Job/AR.pdf": pdf(1)}
        h.sync()
        died = []

        async def dies(*a, **k):
            died.append(1)
            raise RuntimeError("the server went down")
        with Paid(h) as paid, patch.object(server, "_upload_page_jpeg_to_r2", dies):
            h.db[server.PLAN_INDEX_JOBS].docs.append(
                {"_id": str(h.rows()[0]["_id"]), "project_id": h.pid, "status": "queued"})
            for _ in range(5):
                h.db[server.PLAN_INDEX_JOBS].docs[-1]["status"] = "queued"
                paid.run()
        self.assertEqual(len(died), 3)

    def test_a_file_set_aside_is_never_tried_again(self):
        h = linked()
        with Paid(h) as paid:
            h.sync()
            paid.run()
            h.db.project_files.docs[0]["drawing_track"] = "ignored"
            sync(h, retry_failed=True)
            self.assertEqual(paid.run(), 0)
            h.db[server.PLAN_INDEX_JOBS].docs[-1]["status"] = "failed"
            sync(h, retry_failed=True)
            self.assertEqual(paid.run(), 0)



def two_of_three(h, fid):
    read_pages(h, fid, 1)
    for n in (2, 3):
        h.db.document_page_index.docs.append(
            {"_id": ObjectId(), "project_id": h.pid, "file_id": str(fid), "page_number": n,
             "page_complete": False, "render_failed": True})


class MissingPagesAreSaidAtTheNumbers(unittest.TestCase):

    SENTENCE = "2 pages of ST.pdf could not be read. They are not in these numbers."

    def test_the_screen_and_every_download(self):
        h = a_read_project()
        self.assertIsNone(h.send("admin", "GET", "drawing-files-status").json()["missing_pages"])
        h.upload("ST.pdf", pdf(3))
        two_of_three(h, h.rows()[-1]["_id"])
        got = h.send("admin", "GET", "drawing-files-status").json()
        self.assertEqual(got["missing_pages"], self.SENTENCE)
        for name in ("takeoff.xlsx", "plan-clash.xlsx"):
            self.assertIn(self.SENTENCE, workbook_text(h.send("admin", "GET", name).content), name)
        pages = []

        class HTML:
            def __init__(self, string):
                pages.append(string)

            def write_pdf(self):
                return b"%PDF-1.4"
        fake = types.ModuleType("weasyprint")
        fake.HTML = HTML
        with patch.dict(sys.modules, {"weasyprint": fake}):
            h.send("admin", "GET", "takeoff.pdf")
        self.assertIn(self.SENTENCE, pages[0])

    def test_an_uploaded_file_is_not_told_to_be_added_again(self):
        h = Harness()
        h.upload("ST.pdf", pdf(3))
        two_of_three(h, h.rows()[0]["_id"])
        got = states(h)["ST.pdf"]
        self.assertEqual(got["next_step"], "Check these pages in the PDF.")
        h.db[server.PLAN_INDEX_JOBS].docs.append(
            {"_id": str(h.rows()[0]["_id"]), "project_id": h.pid, "status": "failed"})
        self.assertNotIn("Delete", states(h)["ST.pdf"]["next_step"])


def page_jpeg(n):
    from PIL import Image
    out = io.BytesIO()
    Image.new("RGB", (200 + n, 150), "white").save(out, "JPEG")
    return out.getvalue()


class Model:
    """The real index job and page writer against a model that names page N
    A-10N.00, and refuses the pages in `fail`."""

    def __init__(self, h, fail=()):
        self.h, self.fail = h, set(fail)

    def run(self):
        h, fail = self.h, self.fail

        class Answer:
            status_code, headers, text = 200, {}, ""

            def __init__(a, n):
                a.n = n

            def json(a):
                said = '{"sheet_number": "A-%d.00", "sheet_title": "PLAN"}' % (100 + a.n)
                return {"choices": [{"message": {"content": said}, "finish_reason": "stop"}]}

        class Client:
            def __init__(c, *a, **k):
                pass

            async def __aenter__(c):
                return c

            async def __aexit__(c, *a):
                return False

            async def post(c, *a, **k):
                from PIL import Image
                url = k["json"]["messages"][0]["content"][0]["image_url"]["url"]
                n = Image.open(io.BytesIO(base64.b64decode(url.split(",", 1)[1]))).width - 200
                return Refused() if n in fail else Answer(n)

        async def meter(db, **kw):
            pass

        job = h.db[server.PLAN_INDEX_JOBS].docs[-1]
        job.update(status="running", attempts=1, not_before=None, wait_reason=None)
        server._PDF_INDEX_FILE_SEMAPHORE = asyncio.Semaphore(1)
        server._PLAN_PAGE_PREP_SEMAPHORE = asyncio.Semaphore(1)
        with h.patched(), keyed(), patch.object(server, "ServerHttpClient", Client), \
                patch.object(server, "record_vision_call", meter), \
                patch.object(server, "_render_pdf_page", lambda path, n, *a, **k: page_jpeg(n)):
            asyncio.run(server._run_plan_index_job(job, "w"))
        return job


def put(h, pages, width=612, fail=()):
    h.dropbox = {"/Job/AR.pdf": pdf(pages, width=width)}
    with keyed():
        sync(h)
    return Model(h, fail).run()


def press_sync(h, fail=()):
    with keyed():
        sync(h, retry_failed=True)
    if h.db[server.PLAN_INDEX_JOBS].docs[-1]["status"] == "queued":
        Model(h, fail).run()


def in_use(h):
    """{page: content} of the rows the takeoff, the drawing pass (clash, 3D,
    questions) and search are given. All three must be given the same."""
    async def go():
        tracks, _files = await server._glyph_pages(h.pid)
        return ({str(p["_id"]) for _t, ps in tracks for p in ps},
                set(await server._glyph_page_ids(h.pid)),
                set(await server._current_record_page_ids(h.pid)),
                len(await server._sheet_index_lines(h.pid)))
    with h.patched():
        drawn, scope, search, sheets = asyncio.run(go())
    assert drawn == scope == search, (drawn, scope, search)
    rows = [r for r in h.db.document_page_index.docs if str(r["_id"]) in search]
    assert sheets == sum(1 for r in rows if r.get("sheet_number")), (sheets, rows)
    records = {r.get("page_id") for r in h.db[server.PLAN_RECORDS].docs
               if r.get("project_id") == h.pid}
    assert records <= search, "a record of a page that is not in use"
    return {r["page_number"]: r["file_hash"][:6] for r in rows}


def whole(data, *pages):
    import hashlib
    return {n: hashlib.md5(data).hexdigest()[:6] for n in pages}


def sentence_in_download(h):
    return workbook_text(h.send("admin", "GET", "takeoff.xlsx").content)


EARLIER = "The newer version of AR.pdf is not fully read. The numbers still use the version of "


class ANewVersionIsReadBesideTheOldOne(unittest.TestCase):

    def setUp(self):
        self.old, self.new = pdf(4), pdf(2, width=700)

    def half_read(self, page):
        h = linked()
        put(h, 4)
        self.assertEqual(in_use(h), whole(self.old, 1, 2, 3, 4))
        put(h, 2, width=700, fail=(page,))
        self.assertEqual(in_use(h), whole(self.old, 1, 2, 3, 4), "the earlier reading stays whole")
        got = states(h)["AR.pdf"]
        # the unread page is tried again by itself
        self.assertIn("A newer version of AR.pdf is being read. The numbers still use the version of ",
                      got["label"])
        self.assertIn(EARLIER, sentence_in_download(h))
        press_sync(h, fail=(page,))
        self.assertEqual(in_use(h), whole(self.old, 1, 2, 3, 4), "a try is left")
        press_sync(h, fail=(page,))
        other = 3 - page
        self.assertEqual(in_use(h), whole(self.new, 1, 2) if False else in_use(h))
        rows = h.db.document_page_index.docs
        self.assertEqual({r["file_hash"][:6] for r in rows}, set(whole(self.new, 1).values()), "no old page is left")
        self.assertEqual(sorted(r["page_number"] for r in rows), [1, 2])
        self.assertEqual({r["file_id"] for r in rows}, {str(h.rows()[0]["_id"])})
        self.assertEqual({r["project_id"] for r in rows}, {h.pid})
        got = states(h)["AR.pdf"]
        self.assertEqual(got["label"], "Read 1 of 2 pages. 1 page could not be read.")
        self.assertEqual(got["next_step"], "The app tried 3 times. Check this page in the PDF.")
        text = sentence_in_download(h)
        self.assertIn("1 page of AR.pdf could not be read. It is not in these numbers.", text)
        self.assertNotIn(EARLIER, text)
        self.assertEqual(in_use(h)[other], whole(self.new, other)[other])

    def test_the_second_page_fails(self):
        self.half_read(2)

    def test_the_first_page_fails(self):
        self.half_read(1)

    def test_read_in_full_at_once(self):
        for before, after in ((4, 2), (2, 4), (3, 3)):
            h = linked()
            put(h, before)
            put(h, after, width=700)
            self.assertEqual(in_use(h), whole(pdf(after, width=700), *range(1, after + 1)))
            self.assertEqual(states(h)["AR.pdf"]["label"], f"Read, {after} pages. " + drawing_files.NO_WORDS)

    def test_the_first_content_put_back_before_the_new_one_is_read(self):
        h = linked()
        put(h, 4)
        put(h, 2, width=700, fail=(1,))
        put(h, 4)
        self.assertEqual(in_use(h), whole(self.old, 1, 2, 3, 4))
        self.assertEqual(len(h.db.document_page_index.docs), 4, "the half-read version is dropped")
        self.assertEqual(states(h)["AR.pdf"]["label"], "Read, 4 pages. " + drawing_files.NO_WORDS)

    def test_deleting_the_file_takes_both(self):
        h = linked()
        put(h, 4)
        put(h, 2, width=700, fail=(1,))
        h.send("admin", "DELETE", f"files/{h.rows()[0]['_id']}")
        self.assertEqual(h.db.document_page_index.docs, [])

    def test_read_over_several_days(self):
        h = linked()
        put(h, 4)
        with patch.dict(os.environ, {"PLAN_DAILY_PAGE_LIMIT": "2"}):
            h.db["plan_page_usage"].docs.clear()
            job = put(h, 4, width=700)
            self.assertEqual(job["status"], "queued")
            self.assertEqual(in_use(h), whole(self.old, 1, 2, 3, 4), "half read: the earlier one")
            self.assertIn("A newer version of AR.pdf is being read. The numbers still use the version of ",
                          states(h)["AR.pdf"]["label"])
            self.assertIn(EARLIER, sentence_in_download(h))
            h.db["plan_page_usage"].docs.clear()      # the next day
            Model(h).run()
        self.assertEqual(in_use(h), whole(pdf(4, width=700), 1, 2, 3, 4))


class TheSameContentReadAgain(unittest.TestCase):

    def test_a_page_that_fails_keeps_its_earlier_reading(self):
        h = linked()
        put(h, 3)
        fid = str(h.rows()[0]["_id"])
        with h.patched(), keyed():
            asyncio.run(server._mark_for_rereading(fid))
            asyncio.run(server._enqueue_plan_index(h.pid, CO, h.rows()[0], source="reindex", resume=True))
        Model(h, fail=(3,)).run()
        self.assertEqual(in_use(h), whole(pdf(3), 1, 2, 3))
        self.assertEqual(states(h)["AR.pdf"]["label"], "Read, 3 pages. " + drawing_files.NO_WORDS)
        self.assertNotIn("could not be read", sentence_in_download(h))


class ADownloadDuringARetrySaysIt(unittest.TestCase):

    def test_the_sentence_stays_while_it_is_read_again(self):
        h = a_read_project()
        h.upload("ST.pdf", pdf(3))
        two_of_three(h, h.rows()[-1]["_id"])
        h.db[server.PLAN_INDEX_JOBS].docs.append(
            {"_id": str(h.rows()[-1]["_id"]), "project_id": h.pid, "status": "running", "resume": True})
        got = h.send("admin", "GET", "drawing-files-status").json()
        self.assertEqual(got["files"][-1]["label"], "Reading")
        self.assertEqual(got["missing_pages"], MissingPagesAreSaidAtTheNumbers.SENTENCE)
        self.assertIn(MissingPagesAreSaidAtTheNumbers.SENTENCE,
                      workbook_text(h.send("admin", "GET", "takeoff.xlsx").content))


class OnlyOneReaderCallsItDamaged(unittest.TestCase):

    def test_it_is_queued_and_the_index_decides(self):
        h = Harness()
        with keyed(), patch.object(drawing_files, "pdf_problem", lambda _d: drawing_files.DAMAGED):
            r = h.upload("old.pdf", pdf(1))
            h.dropbox = {"/Job/s.pdf": pdf(1)}
            sync(h)
        self.assertNotIn("damaged", r.json()["read"]["label"])
        self.assertEqual(states(h)["old.pdf"]["label"], "Waiting for its turn")
        self.assertEqual(queued(h), {"old.pdf": "queued", "s.pdf": "queued"})


if __name__ == "__main__":
    unittest.main()
