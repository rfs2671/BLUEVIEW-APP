"""Two things a reading must not trip over. The app before this one kept the
pages of a longer, earlier version of a drawing after the end of the new one:
every reading opened a page that is not there and failed. And a server that
stopped between saving a drawing and queueing it left it unread for good."""
from __future__ import annotations

import asyncio
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import beta_files_harness as F  # noqa: E402
import plan_run_harness as H  # noqa: E402
from plan_run_harness import server  # noqa: E402
import test_counts_stand_on_the_pages_in_use as C  # noqa: E402

import lib.plan_page  # noqa: E402

COUNT = {"MH-1": 2, "MH-2": 1, "AR": 2}


class _Page:
    """As lib.plan_page.PlanPage: a page past the end cannot be opened."""

    def __init__(self, path, number, cache_dir=None):
        with open(path, "rb") as fh:
            if number > COUNT[fh.read().decode()]:
                raise RuntimeError("Failed to load page.")


def total(data):
    return COUNT[data.decode()]


def leftover(job, fid, *, page=3, sheet=("M-103.00", "FOURTH FLOOR HVAC PLANS"), status="done"):
    """The live app read a version of 2 sheets over one of 3: the third stays."""
    like = next(r for r in job.db["document_page_index"].docs if r["file_id"] == fid)
    job.db["document_page_index"].docs.append({
        **like, "_id": H.ObjectId(), "page_number": page, "file_hash": C.md5("the longer version"),
        "sheet_number": sheet[0], "sheet_title": sheet[1]})
    if status:
        job.db[server.PLAN_INDEX_JOBS].docs.append(
            {"_id": fid, "project_id": job.pid, "company_id": "co", "file_name": "MH.pdf",
             "status": status, "pages_total": 2})


def play(body):
    async def inner(job):
        with patch.object(lib.plan_page, "PlanPage", _Page), \
                patch.object(server, "_pdf_total_pages", total):
            await body(job)
    C.play(inner)


def pages_of(job, fid):
    return sorted(r["page_number"] for r in job.db["document_page_index"].docs if r["file_id"] == fid)


class PagesPastTheEndOfADrawing(unittest.TestCase):

    def test_a_shorter_version_the_app_before_read(self):
        for status in ("done", None):       # None: read before there was a queue
            async def body(job):
                job.add("AR")
                fid = job.add("MH-1")
                leftover(job, fid, status=status)
                await job.settles()
                await job.reads()
                self.assertEqual(await job.accepts(), [16])
                self.assertEqual(await job.box(), "")
                self.assertEqual(pages_of(job, fid), [1, 2])
                files = await server._drawing_states(job.pid, admin=True)
                self.assertEqual([s["label"] for f, s in files if str(f["_id"]) == fid], ["Read, 2 pages"])
            with self.subTest(status=status):
                play(body)

    def test_the_sheet_moved_to_a_drawing_of_its_own(self):
        """The page left behind hid the sheet's new place."""
        async def body(job):
            job.add("AR")
            job.add("MH-2")
            leftover(job, job.add("MH-1", days=3))
            await job.settles()
            await job.reads()
            self.assertEqual(await job.accepts(), [32])
        play(body)

    def test_what_is_still_a_page_or_still_to_be_read_stays(self):
        """Nothing is removed on a guess."""
        def half(job, fid):             # a page of the new version not read yet
            leftover(job, fid, status="failed")

        def queued(job, fid):
            leftover(job, fid, status="queued")

        def beside(job, fid):           # a newer version is read beside it
            leftover(job, fid)
            job.file(fid).update(next_hash="newer", next_pages=1)

        def other(job, fid):            # the stored PDF is not the one these pages came from
            leftover(job, fid)
            job.r2.objects[job.file(fid)["r2_key"]] = b"MH-2"

        def unopened(job, fid):
            leftover(job, fid)
            job.r2.objects.pop(job.file(fid)["r2_key"])

        for state in (half, queued, beside, other, unopened):
            async def body(job):
                fid = job.add("MH-1")
                state(job, fid)
                await server._drop_pages_past_the_end(job.pid)
                self.assertEqual(pages_of(job, fid), [1, 2, 3])
            with self.subTest(state.__name__):
                play(body)

    def test_a_drawing_with_nothing_left_behind_is_not_fetched(self):
        async def body(job):
            job.add("MH-1")
            with patch.object(job.r2, "get_object", side_effect=AssertionError("fetched")):
                await server._drop_pages_past_the_end(job.pid)
        play(body)


class SyncBeforeTheFirstReading(unittest.TestCase):

    def test_only_the_unread_page_is_tried_again(self):
        """The page left behind made the whole drawing look like a new version."""
        h = F.Harness()
        h.dropbox = {"/Job/MH.pdf": F.pdf(2)}
        with patch.object(server, "QWEN_API_KEY", "k"):
            h.sync()
            f, mine = h.rows()[0], C.hashlib.md5(F.pdf(2)).hexdigest()
            for page, content, read in ((1, mine, True), (2, mine, False), (3, C.md5("longer"), True)):
                h.db["document_page_index"].docs.append({
                    "_id": H.ObjectId(), "project_id": h.pid, "file_id": str(f["_id"]), "page_number": page,
                    "file_hash": content, "index_version": 3, "page_complete": read, "indexed_at": C.THEN})
            h.db[server.PLAN_INDEX_JOBS].docs[0]["status"] = "done"
            with h.patched():
                asyncio.run(server._sync_project_to_r2(h.pid, F.CO, "/Job", retry_failed=True))
                new = asyncio.run(server._reads_a_new_version(h.rows()[0], str(f["_id"]), mine))
        self.assertEqual(h.db[server.PLAN_INDEX_JOBS].docs[0]["status"], "queued")
        self.assertEqual(sorted(p["page_number"] for p in h.db["document_page_index"].docs), [1, 2])
        self.assertFalse(new)


async def stops(*a, **k):
    raise asyncio.CancelledError()


async def blip(*a, **k):
    raise RuntimeError("no primary")


class ASavedDrawingIsAlwaysRead(unittest.TestCase):

    def jobs(self, h):
        return {j["file_name"]: j["status"] for j in h.db[server.PLAN_INDEX_JOBS].docs}

    def later(self, h, seconds=600):
        """The next process's timer, some time after."""
        for f in h.db.project_files.docs:
            if f.get("to_index"):
                f["to_index"]["at"] -= timedelta(seconds=seconds)
        with h.patched():
            asyncio.run(server._queue_left_behind())

    def cut(self, h, work, how):
        with patch.object(server, "QWEN_API_KEY", "k"), patch.object(server, "_enqueue_plan_index", how):
            try:
                work()
            except asyncio.CancelledError:
                pass

    def test_a_new_and_a_replaced_drawing_from_dropbox(self):
        for how in (stops, blip):
            with self.subTest(how.__name__):
                h = F.Harness()
                h.dropbox = {"/Job/AR.pdf": F.pdf(1)}
                self.cut(h, h.sync, how)
                self.assertEqual(self.jobs(h), {})
                self.later(h)
                self.assertEqual(self.jobs(h), {"AR.pdf": "queued"})
                h.db[server.PLAN_INDEX_JOBS].docs[0]["status"] = "done"
                self.later(h)
                self.assertEqual(self.jobs(h), {"AR.pdf": "done"}, "queued once, not again")
                h.dropbox = {"/Job/AR.pdf": F.pdf(2)}
                self.cut(h, h.sync, how)
                self.later(h)
                self.assertEqual(self.jobs(h), {"AR.pdf": "queued"})

    def test_an_upload(self):
        h = F.Harness()
        self.cut(h, lambda: h.upload("UP.pdf", F.pdf(1)), blip)
        self.assertEqual(len(h.rows()), 1)
        self.later(h)
        self.assertEqual(self.jobs(h), {"UP.pdf": "queued"})

    def test_a_drawing_being_saved_now_is_left_to_its_own_request(self):
        h = F.Harness()
        self.cut(h, lambda: h.upload("UP.pdf", F.pdf(1)), blip)
        self.later(h, seconds=0)
        self.assertEqual(self.jobs(h), {})

    def test_nothing_is_left_to_do_after_a_normal_save(self):
        h = F.Harness()
        h.dropbox = {"/Job/AR.pdf": F.pdf(1)}
        with patch.object(server, "QWEN_API_KEY", "k"):
            h.sync()
            h.upload("UP.pdf", F.pdf(1))
        self.assertEqual(self.jobs(h), {"AR.pdf": "queued", "UP.pdf": "queued"})
        self.assertEqual([f for f in h.rows() if f.get("to_index")], [])

    def test_a_drawing_deleted_or_locked_meanwhile(self):
        for gone in ({"is_deleted": True}, {"read_problem": "password"}):
            with self.subTest(gone):
                h = F.Harness()
                self.cut(h, lambda: h.upload("UP.pdf", F.pdf(1)), blip)
                h.rows()[0].update(gone)
                self.later(h)
                self.assertEqual(self.jobs(h), {})

    def test_the_timer_does_it(self):
        """_run_tick is what the running server calls every few seconds."""
        h = F.Harness()
        self.cut(h, lambda: h.upload("UP.pdf", F.pdf(1)), blip)
        for f in h.rows():
            if f.get("to_index"):
                f["to_index"]["at"] = datetime.now(timezone.utc) - timedelta(hours=1)
        with h.patched():
            asyncio.run(server._run_tick())
        self.assertEqual(self.jobs(h), {"UP.pdf": "queued"})


class TheSameBytesAreNoChange(unittest.TestCase):

    def test_an_unread_page_of_an_old_reading_tried_again(self):
        """A drawing from before arrivals were dated keeps its date when Sync
        copies the same bytes to try a page again."""
        for version in (1, 2):
            h = F.Harness()
            h.dropbox = {"/Job/AR.pdf": F.pdf(1)}
            with patch.object(server, "QWEN_API_KEY", "k"):
                h.sync()
                then = datetime.now(timezone.utc) - timedelta(days=9)
                h.rows()[0].update(created_at=then, updated_at=then, cache_version=version)
                h.rows()[0].pop("content_changed_at")
                h.db[server.PLAN_INDEX_JOBS].docs[0]["status"] = "failed"
                with h.patched():
                    asyncio.run(server._sync_project_to_r2(h.pid, F.CO, "/Job", retry_failed=True))
            self.assertEqual(self.queued(h), "queued")
            with self.subTest(version=version):
                self.assertEqual(server.drawing_files.arrived(h.rows()[0]), then)

    def queued(self, h):
        return h.db[server.PLAN_INDEX_JOBS].docs[0]["status"]


class ASheetReadAfterAReadingOfTheAppBefore(unittest.TestCase):
    """That app kept no list of the pages a reading had. A sheet Sync reads later
    is not in its numbers, whatever the sheet carries, and that is said."""

    def box_after(self, change, unread=(2,)):
        got = {}

        async def body(job):
            for c in C.READ:
                job.add(c)
            fid = job.add("PL")
            pages = [r for r in job.db["document_page_index"].docs if r["file_id"] == fid]
            late = [r for r in pages if r["page_number"] in unread]
            for r in late:
                r.update(page_complete=False, index_state="failed")
            await job.settles()
            await job.reads()
            job.db[server.PLAN_READ_FILES].docs.clear()
            self.assertEqual(await job.box(), "")
            change(job, fid, late)
            await job.settles()
            self.assertEqual(await job.accepts(), [32])
            got.update(box=await job.box(), download=await server._drawings_changed_sentence(job.pid) or "")
        sheets = {"PL": [("P-102.00", "THIRD FLOOR PLUMBING PLAN"), ("S-102.00", "THIRD FLOOR FRAMING PLAN")]}
        with patch.dict(C.SHEETS, sheets):
            C.play(body)
        return got

    @staticmethod
    def read(job, fid, late):
        for r in late:
            r.update(page_complete=True, index_state="ok", indexed_at=datetime.now(timezone.utc))

    def test_one_page_and_a_whole_file(self):
        for unread in ((1,), (2,), (1, 2)):
            with self.subTest(unread):
                got = self.box_after(self.read, unread)
                self.assertRegex(got["box"], r"^PL \d\.pdf was read after these numbers were made\.$")
                self.assertIn(got["box"], got["download"])

    def test_tried_again_and_still_unread(self):
        def tried(job, fid, late):
            for r in late:
                r.update(indexed_at=datetime.now(timezone.utc))
        self.assertEqual(self.box_after(tried)["box"], "")

    def test_a_file_set_aside(self):
        def aside(job, fid, late):
            self.read(job, fid, late)
            job.file(fid)["drawing_track"] = "ignored"
        self.assertEqual(self.box_after(aside)["box"], "")


class ThePdfOfAnotherDrawing(unittest.TestCase):
    """The app before this one kept every file of one name under one key: the
    pages of the first are right and its stored PDF is the other drawing."""

    def left(self, *, first, second, name="plan.pdf"):
        """What that app stored for two folders' files, added at different times."""
        h = F.Harness()
        h.dropbox = {f"/Job/arch/{name}": first, f"/Job/plumb/{name}": second}
        with patch.object(server, "QWEN_API_KEY", "k"):
            h.sync()
        then = datetime.now(timezone.utc) - timedelta(days=9)
        key = f"{F.CO}/{h.pid}/{name}"
        h.store.objects = {key: second}
        for f, data in zip(h.rows(), (first, second)):
            f.pop("content_changed_at")
            f.update(created_at=then, updated_at=then, r2_key=key)
            h.db["document_page_index"].docs.append({
                "_id": H.ObjectId(), "project_id": h.pid, "file_id": str(f["_id"]), "page_number": 1,
                "file_hash": C.hashlib.md5(data).hexdigest(), "index_version": 3, "page_complete": True,
                "indexed_at": then + timedelta(minutes=5)})
        self.status(h, "done")
        return h

    def status(self, h, status):
        for j in h.db[server.PLAN_INDEX_JOBS].docs:
            j["status"] = status

    def again(self, h):
        """The nightly sync; how many files it copied."""
        copied = []
        put = h.store.put_object
        with patch.object(server, "QWEN_API_KEY", "k"), patch.object(
                h.store, "put_object", lambda **k: (copied.append(k["Key"]), put(**k))):
            h.sync()
        return len(copied)

    def test_each_gets_its_own_again_once(self):
        a, b = F.pdf(1), F.pdf(2)
        h = self.left(first=a, second=b)
        then = h.rows()[0]["created_at"]
        self.assertEqual(self.again(h), 2)
        self.assertEqual([h.bytes_of(f) for f in h.rows()], [a, b])
        # numbers made before this were made from the other drawing: they are said to be old
        arrived = [server.drawing_files.arrived(f) for f in h.rows()]
        self.assertGreater(arrived[0], then)
        self.assertEqual(arrived[1], then)
        self.assertEqual({j["status"] for j in h.db[server.PLAN_INDEX_JOBS].docs}, {"queued"})
        self.assertTrue(all(j["resume"] for j in h.db[server.PLAN_INDEX_JOBS].docs), "pages already read are kept")
        self.status(h, "done")
        self.assertEqual(self.again(h), 0)

    def test_a_reading_made_before_the_night(self):
        """It had no list of what it opened wrongly: the file whose PDF was
        another's is named, and one whose PDF was right all along is not."""
        a, b = F.pdf(1), F.pdf(2)
        for first, said in ((a, "plan.pdf was read after these numbers were made."), (b, None)):
            h = self.left(first=first, second=b)

            async def reads():
                await server._record_reading_files(
                    h.pid, await server._drawing_identities(h.pid), {str(f["_id"]): 1 for f in h.rows()},
                    sheets=[], counted=[])

            async def indexed():
                for f in h.rows():
                    await server._record_read(h.pid, f, str(f["_id"]), C.hashlib.md5(h.bytes_of(f)).hexdigest())
                return await server._drawings_changed(h.pid)
            with h.patched():
                asyncio.run(reads())
            self.again(h)
            with h.patched():
                got = asyncio.run(indexed())
            with self.subTest(said):
                self.assertEqual((got or {}).get("sentence"), said)

    def test_the_second_download_failed(self):
        """The first has moved to a key of its own: the other is still in doubt."""
        a, b = F.pdf(1), F.pdf(2)
        h = self.left(first=b, second=a)
        h.store.objects = {k: b for k in h.store.objects}       # the first was stored last
        real = h._dropbox

        async def no_second(company, method, url, **kw):
            if url.endswith("download") and "/plumb/" in kw["headers"]["Dropbox-API-Arg"]:
                return F._Resp(500)
            return await real(company, method, url, **kw)
        with patch.object(h, "_dropbox", no_second):
            self.again(h)
        self.again(h)
        self.assertEqual([h.bytes_of(f) for f in h.rows()], [b, a])

    def test_a_drawing_replaced_and_never_queued(self):
        h = self.left(first=F.pdf(1), second=F.pdf(2))
        gone = h.rows()[1]
        h.db.project_files.docs.remove(gone)
        h.dropbox.popitem()
        f = h.rows()[0]
        f.update(updated_at=datetime.now(timezone.utc), cache_version=2)
        h.store.objects = {f["r2_key"]: F.pdf(1)}
        h.db["document_page_index"].docs[0]["file_hash"] = C.md5("the version before")
        self.assertEqual(self.again(h), 1)
        self.assertEqual({j["status"] for j in h.db[server.PLAN_INDEX_JOBS].docs
                          if j["_id"] == str(f["_id"])}, {"queued"})
        self.status(h, "done")
        self.assertEqual(self.again(h), 0)

    def test_what_is_not_in_doubt_is_not_copied(self):
        def alone(h):
            h.db.project_files.docs.pop()
            h.dropbox.popitem()

        def failed(h):          # the Sync button tries those
            self.status(h, "failed")

        def reading(h):
            self.status(h, "running")

        def aside(h):
            for f in h.rows():
                f["drawing_track"] = "ignored"
        for state in (alone, failed, reading, aside):
            with self.subTest(state.__name__):
                h = self.left(first=F.pdf(1), second=F.pdf(2))
                state(h)
                self.assertEqual(self.again(h), 0)


if __name__ == "__main__":
    unittest.main()
