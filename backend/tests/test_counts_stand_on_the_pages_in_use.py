"""A count is the building's only while every symbol the reading found is still
on a page in use. An identical copy that hides the page, or the deletion of the
copy that was read, takes its symbols out of the count and not its sheet out of
the job: the count is refused, and the app says the drawings changed."""
from __future__ import annotations

import asyncio
import hashlib
import itertools
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import plan_run_harness as H  # noqa: E402
from plan_run_harness import ObjectId, server  # noqa: E402
import test_a_located_count_is_complete_or_refused as L  # noqa: E402

import lib.plan_glyph_pass  # noqa: E402
import lib.plan_page  # noqa: E402
from lib import drawing_files, plan_only, plan_search, rate_limits  # noqa: E402

THEN = datetime.now(timezone.utc) - timedelta(days=9)
SHEETS = {"MH-1": [("M-001.00", "SCHEDULES"), ("M-102.00", "THIRD FLOOR HVAC PLANS")],
          "MH-2": [("M-103.00", "FOURTH FLOOR HVAC PLANS")],
          "AR": [("A-102.00", "THIRD FLOOR PLAN"), ("A-103.00", "FOURTH FLOOR PLAN")],
          "PERMIT": [(None, "BUILDING PERMIT")]}
READ = ("MH-1", "MH-2", "AR")
md5 = lambda s: hashlib.md5(s.encode()).hexdigest()  # noqa: E731


class _Page:
    def __init__(self, *a, **k):
        pass


def fans(pages, open_page, schedules, door_pages, track="filed", **kw):
    """The pass: 16 fans on each mechanical plan it is given."""
    by = {str(p["sheet_number"]): p for p in pages}
    rows = []
    for level, units in (("102", "3A 3B 3C 3D"), ("103", "4A 4B 4C 4D")):
        mech, arch = by.get(f"M-{level}.00"), by.get(f"A-{level}.00")
        if not mech or not arch:
            continue
        open_page(mech)
        for r in L._floor(level, L.EF, [("EF-1", u) for u in units.split() for _ in range(4)]):
            r.update({k: mech[k] for k in ("project_id", "company_id", "file_id", "file_hash", "page_id", "page_number")})
            r["payload"]["track"] = track
            r["payload"]["arch"].update(file_id=arch["file_id"], page_id=arch["page_id"], page_number=arch["page_number"])
            rows.append(r)
    return {"rows": rows, "walls": [], "areas": [], "stairs": [], "summary": {"door": {}}}


class Job:
    """A job whose fans are on two PDFs."""

    def __init__(self):
        self.db, self.r2 = H.YieldingDB(), H.FakeR2()
        self.pid, self.n = H.add_project(self.db, "co"), 0
        H.add_user(self.db, "a@t.test", "co")
        self.client = H.Client()

    def add(self, content, *, days=0, at=None, dropbox=True):
        """One PDF, already indexed, `days` newer than the first ones, or come `at`."""
        self.n += 1
        fid = H.add_file(self.db, self.r2, self.pid, "co", content.encode(), name=f"{content} {self.n}.pdf")
        at = at or THEN + timedelta(days=days, seconds=self.n)
        self.db.project_files.docs[-1].update(
            created_at=at, content_changed_at=at, size=5, dropbox_content_hash=f"dh-{content}" if dropbox else "",
            dropbox_path=f"/job/{self.n}.pdf" if dropbox else "")
        for i, (number, title) in enumerate(SHEETS[content], 1):
            page = {"_id": ObjectId(), "project_id": self.pid, "company_id": "co", "file_id": fid,
                    "file_name": f"{content} {self.n}.pdf", "file_hash": md5(content), "page_number": i,
                    "sheet_number": number, "sheet_title": title, "index_version": 3, "page_complete": True,
                    "superseded_by": None, "indexed_at": at}
            self.db["document_page_index"].docs.append(page)
            if number == "M-001.00":
                self.db[server.PLAN_RECORDS].docs.append({
                    "_id": ObjectId(), "project_id": self.pid, "file_id": fid, "page_number": i,
                    "page_id": str(page["_id"]), "sheet_number": number, "record_type": "schedule",
                    "tier": "schedule_cell",
                    "payload": {"name": L.EF, "columns": ["TAG", "CFM"], "rows": [["EF-1", "50"]]}})
        return fid

    async def reads(self):
        kind, error = await server._run_reading(self.pid, {"requested_by": "a"})
        assert kind == "done", (kind, error)

    async def delete(self, fid):
        r = await self.client.request("a@t.test", "DELETE", f"/api/projects/{self.pid}/files/{fid}")
        assert r.status_code == 200, r.text

    def file(self, fid):
        return next(f for f in self.db.project_files.docs if str(f["_id"]) == fid)

    async def settles(self):
        await server._supersede_plan_pages(self.pid)

    async def accepts(self):
        """Which building totals of the fans the chat would state."""
        records = await server._glyph_evidence(self.pid, "exhaust fans")
        return [n for n in (16, 32) if plan_search.answer_is_grounded(
            f"There are {n} EF-1.", records, intent="count")[0]]

    async def written_again(self, content, page, new=None):
        """One page of a PDF indexed again: with the same content, or a `new` one."""
        fid = self.ids[content]
        row = next(r for r in self.db["document_page_index"].docs
                   if r["file_id"] == fid and r["page_number"] == page)
        row.update(file_hash=md5(new or content), indexed_at=datetime.now(timezone.utc))
        if new:
            self.file(fid).update(content_changed_at=row["indexed_at"], dropbox_content_hash=f"dh-{new}")
        await server._write_page_records(
            project_id=self.pid, company_id="co", file_id=fid, file_hash=row["file_hash"],
            page_number=page, fields={}, boilerplate=set(), page_id=str(row["_id"]))

    async def box(self):
        return (await server._drawings_changed(self.pid) or {}).get("sentence") or ""


def play(body):
    job = Job()
    # (the fake database has no nested $elemMatch; no plan-only family here)
    every = lambda pid, ids: {"project_id": pid, "page_id": {"$in": list(ids)}, "record_type": "none"}  # noqa: E731

    async def main():
        try:
            with patch.object(server, "db", job.db), patch.object(server, "_r2_client", job.r2), \
                    patch.object(server, "R2_BUCKET_NAME", "b"), \
                    patch.object(lib.plan_page, "PlanPage", _Page), \
                    patch.object(plan_only, "record_query", every), \
                    patch.object(rate_limits._COUNTER, "hit", lambda *a, **k: (True, 0, 1)), \
                    patch.object(server.auth_rate_limiter, "is_allowed", lambda *a: True), \
                    patch.object(lib.plan_glyph_pass, "run_pass", fans):
                await body(job)
        finally:
            await H.die(job.db)
    asyncio.run(main())


class ACopyNeverHalvesTheCount(unittest.TestCase):

    def after(self, change, accepted, *, before=None, forget=False, changed=True):
        async def body(job):
            job.ids = {c: job.add(c) for c in READ}
            if before:
                await before(job)
            await job.settles()
            await job.reads()
            self.assertEqual(await job.accepts(), [32], "the reading itself")
            self.assertEqual(await job.box(), "")
            if forget:                      # the app before this kept nothing about a reading
                job.db[server.PLAN_READ_FILES].docs.clear()
            await change(job)
            await job.settles()
            self.assertEqual(await job.accepts(), accepted)
            self.assertEqual("The drawings changed" in await job.box(), changed, await job.box())
            await job.reads()
            self.assertEqual((await job.accepts(), await job.box()), ([32], ""), "after Update from drawings")
        play(body)

    async def newer_copy(self, job):
        job.copy = job.add("MH-2", days=3)

    def test_a_newer_copy_is_added(self):
        for dropbox in (True, False):       # in a second Dropbox folder, or uploaded again
            async def change(job):
                job.add("MH-2", days=3, dropbox=dropbox)
            with self.subTest(dropbox=dropbox):
                self.after(change, [])

    def test_a_copy_added_after_a_reading_of_the_app_before_this(self):
        self.after(self.newer_copy, [], forget=True)

    def test_the_page_says_its_content_before_the_symbol_does(self):
        async def change(job):
            for r in job.db[server.PLAN_RECORDS].docs:
                r["file_hash"] = "another mark"
            job.add("MH-2", days=3)
        for forget in (False, True):
            with self.subTest(forget=forget):
                self.after(change, [], forget=forget)

    def test_a_copy_that_hides_nothing(self):
        async def change(job):
            job.add("MH-2", days=-3)
        self.after(change, [32], changed=False)

    def test_a_copy_of_the_floor_plans(self):
        """The fans stand on the mechanical sheets: none is lost."""
        async def change(job):
            job.add("AR", days=3)
        self.after(change, [32], changed=False)

    def test_the_copy_that_was_read_is_deleted(self):
        async def change(job):
            await job.delete(job.copy)
        self.after(change, [], before=self.newer_copy)

    def test_the_copy_that_was_read_is_set_aside(self):
        async def change(job):
            job.file(job.copy)["drawing_track"] = "ignored"
        self.after(change, [], before=self.newer_copy)

    def test_the_copy_that_was_not_read_is_deleted(self):
        async def change(job):
            await job.delete(job.ids["MH-2"])
        self.after(change, [32], before=self.newer_copy, changed=False)

    def test_a_sheet_read_again_in_place(self):
        """The same content indexed again clears the symbols found on it."""
        for forget in (False, True):
            with self.subTest(forget=forget):
                self.after(lambda job: job.written_again("MH-2", 1), [], forget=forget)

    def test_a_sheet_replaced(self):
        for forget in (False, True):
            with self.subTest(forget=forget):
                self.after(lambda job: job.written_again("MH-2", 1, "MH-2 newer"), [], forget=forget)

    def test_a_copy_stands_hidden_behind_a_sheet_read_again(self):
        async def before(job):
            job.add("MH-2", days=-3)
        self.after(lambda job: job.written_again("MH-2", 1), [], before=before, forget=True)

    def test_after_an_old_reading_what_costs_no_symbol_refuses_nothing(self):
        async def nothing(job):
            pass

        async def floor_plans(job):         # a copy of them, added after the reading
            job.add("AR", at=datetime.now(timezone.utc))

        async def permit(job):
            job.add("PERMIT", at=datetime.now(timezone.utc))
        for change, changed in ((nothing, False), (floor_plans, False), (permit, True)):
            with self.subTest(change.__name__):
                self.after(change, [32], forget=True, changed=changed)

    def test_a_floor_plan_read_again_in_place(self):
        """The fans placed from it are cleared, and their own sheet is as it was."""
        for forget in (False, True):
            with self.subTest(forget=forget):
                self.after(lambda job: job.written_again("AR", 2), [], forget=forget)

    def test_no_order_of_copies_and_deletions_states_half(self):
        """Every order of three steps: whatever is done, while a copy of each
        PDF is in use the only total stated is the whole one."""
        steps = ("newer", "older", "delete first", "delete last", "aside last")

        async def body(job, order):
            for c in READ:
                job.add(c)
            mine = [f for f in job.db.project_files.docs if f["name"].startswith("MH-2")]
            held = [str(f["_id"]) for f in mine]
            await job.settles()
            await job.reads()
            for i, step in enumerate(order):
                if step in ("newer", "older"):
                    held.append(job.add("MH-2", days=(i + 1) * (1 if step == "newer" else -1)))
                elif len(held) < 2:
                    continue
                elif step == "aside last":
                    job.file(held.pop())["drawing_track"] = "ignored"
                else:
                    await job.delete(held.pop(0 if step == "delete first" else -1))
                await job.settles()
                got = await job.accepts()
                self.assertNotIn(16, got, (order, step))
                self.assertEqual("The drawings changed" in await job.box(), not got, (order, step))
        for order in itertools.permutations(steps, 3):
            play(lambda job, order=order: body(job, order))


class AFileHalfReadByTheAppBeforeThisOne(unittest.TestCase):
    """That app stored a new version over the old one and replaced the page rows
    one by one. A job that failed part way left rows the stored PDF is not of."""

    def refusal(self, *, job="failed", rows=("one", "one"), stored="two", arrived=1, sheets=None, **rec):
        got = {}

        async def body(j):
            fid = j.add("AR")
            f = j.file(fid)
            for k in ("read_hash", "read_r2_key", "content_changed_at"):
                f.pop(k, None)
            f.update(updated_at=THEN + timedelta(days=arrived), **rec)
            j.r2.objects[f["r2_key"]] = stored.encode()
            for r, content in zip(j.db["document_page_index"].docs, rows):
                r["file_hash"] = content and md5(content)
            for r, (number, title, *text) in zip(j.db["document_page_index"].docs, sheets or ()):
                r.update(sheet_number=number, sheet_title=title, raw_text="".join(text))
            if job:
                j.db[server.PLAN_INDEX_JOBS].docs.append({"_id": fid, "project_id": j.pid, "status": job,
                                                          "file_name": f["name"]})
            got["said"] = await server._unkept_copy_refusal(j.pid)
        play(body)
        return got["said"]

    def test_no_page_of_the_new_version_was_read(self):
        self.assertIn("is not fully read", self.refusal() or "")

    def test_some_pages_were(self):
        self.assertIn("is not fully read", self.refusal(rows=("two", "one")) or "")

    def test_the_stored_pdf_is_the_one_the_rows_are_of(self):
        self.assertIsNone(self.refusal(stored="one"), "a rename after it was read")
        self.assertIsNone(self.refusal(stored="one", arrived=-1))

    def test_only_where_reading_the_file_again_ends_it(self):
        """A shorter new version, read in full by that app, left old rows behind
        it. Sync does not read such a file again, so it is not held."""
        for status in ("done", "cancelled", None):
            self.assertIsNone(self.refusal(job=status, rows=("two", "one")), status)

    def test_a_file_set_aside(self):
        self.assertIsNone(self.refusal(drawing_track="ignored"))

    # the three ways a file's pages in use can be left without their PDF
    WAYS = ({"job": "failed"}, {"job": None, "next_pages": 2, "next_hash": md5("two")},
            {"job": None, "unkept_hash": md5("two")})

    def test_a_structural_sheet_of_any_title_is_used(self):
        """The column reader opens every one of them: any may print the column schedule."""
        for way in self.WAYS:
            with self.subTest(way=way):
                self.assertIsNotNone(self.refusal(sheets=[("S-501.00", "BRACED FRAME ISOMETRIC")] * 2, **way))

    def test_a_file_no_reading_uses(self):
        for sheet in ((None, "BUILDING PERMIT"), ("Z-001.00", "ZONING ANALYSIS"), ("A-601.00", "WALL SECTIONS"),
                      ("E-101.00", "ELECTRICAL FLOOR PLAN")):
            for way in self.WAYS:
                with self.subTest(sheet=sheet, way=way):
                    self.assertIsNone(self.refusal(sheets=[sheet, sheet], **way))

    def test_a_file_with_one_sheet_some_step_opens(self):
        permit = (None, "BUILDING PERMIT")
        for sheet in (("A-101.00", "FIRST FLOOR PLAN"), (None, "FIRST FLOOR PLAN"), ("M-102.00", "THIRD FLOOR HVAC PLANS"),
                      ("P-201.00", "1ST FLOOR PLUMBING PLAN"), ("P-501.00", "RISER DIAGRAM"),
                      ("P-601.00", "PLUMBING SCHEDULES"), ("S-101.00", "FIRST FLOOR FRAMING PLAN"),
                      ("S-301.00", "SHEAR WALL SCHEDULE"), ("S-501.00", "STEEL DETAILS"), ("A-601.00", "DOOR SCHEDULE"),
                      ("A-601.00", "WALL SECTIONS", "DOOR SCHEDULE D1 3'-0\"")):
            for way in self.WAYS:
                with self.subTest(sheet=sheet, way=way):
                    self.assertIn("is not fully read", self.refusal(sheets=[permit, sheet], **way) or "")

    def test_only_the_page_no_reading_uses_is_the_old_one(self):
        self.assertIsNone(self.refusal(rows=("two", "one"), sheets=[
            ("A-101.00", "FIRST FLOOR PLAN"), ("A-601.00", "WALL SECTIONS")]))

    def test_the_job_is_read_beside_a_permit_like_that(self):
        async def body(job):
            for c in READ:
                job.add(c)
            fid = job.add("PERMIT")
            f = job.file(fid)
            f.pop("content_changed_at")
            f.update(updated_at=datetime.now(timezone.utc))
            job.r2.objects[f["r2_key"]] = b"damaged"
            job.db[server.PLAN_INDEX_JOBS].docs.append({"_id": fid, "project_id": job.pid, "status": "failed"})
            self.assertEqual(list((await server._pages_without_their_pdf(job.pid)).values()), [f["name"]])
            await job.settles()
            await job.reads()
            self.assertEqual(await job.accepts(), [32])
        play(body)


    def test_a_copy_that_hid_it_is_deleted_as_the_reading_starts(self):
        """Then its pages are the ones in use: they are judged as the reading found them."""
        async def body(job):
            for c in READ:
                job.add(c)
            fid = next(str(f["_id"]) for f in job.db.project_files.docs if f["name"].startswith("AR"))
            copy = job.add("AR", days=3)
            f = job.file(fid)
            f.pop("content_changed_at")
            f.update(updated_at=datetime.now(timezone.utc))
            job.r2.objects[f["r2_key"]] = b"newer"
            job.db[server.PLAN_INDEX_JOBS].docs.append({"_id": fid, "project_id": job.pid, "status": "failed"})
            await job.settles()
            self.assertIsNone(await server._unkept_copy_refusal(job.pid), "the copy is the one read")
            look, seen = server._glyph_pages, []

            async def then_deleted(pid, **kw):
                got = await look(pid, **kw)
                if not seen:
                    seen.append(1)
                    await job.delete(copy)
                    await job.settles()
                return got
            with patch.object(server, "_glyph_pages", then_deleted):
                kind, _error = await server._run_reading(job.pid, {"requested_by": "a"})
            self.assertTrue(seen)
            self.assertNotEqual(kind, "done")
            self.assertIn("is not fully read", await server._unkept_copy_refusal(job.pid) or "")
        play(body)


class TheSentenceNamesNoButton(unittest.TestCase):
    """Not every reader has the button: the screen names it to those who do."""

    def test_the_servers_words(self):
        for said in (drawing_files.changed_sentence(THEN), drawing_files.changed_sentence(None),
                     drawing_files.read_later_sentence(["ST.pdf"])):
            self.assertNotIn("Press", said)
            self.assertRegex(said, r"(were read|were made)\.$")


if __name__ == "__main__":
    unittest.main()
