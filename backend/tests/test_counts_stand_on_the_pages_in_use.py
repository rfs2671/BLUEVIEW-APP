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
          "AR": [("A-102.00", "THIRD FLOOR PLAN"), ("A-103.00", "FOURTH FLOOR PLAN")]}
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

    def add(self, content, *, days=0, dropbox=True):
        """One PDF, already indexed, `days` newer than the first ones."""
        self.n += 1
        fid = H.add_file(self.db, self.r2, self.pid, "co", content.encode(), name=f"{content} {self.n}.pdf")
        at = THEN + timedelta(days=days, seconds=self.n)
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
            job.ids = {c: job.add(c) for c in SHEETS}
            if before:
                await before(job)
            await job.settles()
            await job.reads()
            self.assertEqual(await job.accepts(), [32], "the reading itself")
            self.assertEqual(await job.box(), "")
            if forget:                      # a reading of the app before this was recorded
                for d in job.db[server.PLAN_READ_FILES].docs:
                    d.pop("sheets", None), d.pop("counted", None)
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
        async def change(job):
            await server._write_page_records(
                project_id=job.pid, company_id="co", file_id=job.ids["MH-2"], file_hash=md5("MH-2"),
                page_number=1, fields={}, boilerplate=set(), page_id="p")
        self.after(change, [])

    def test_a_floor_plan_read_again_in_place(self):
        """The fans placed from it are cleared, and their own sheet is as it was."""
        async def change(job):
            await server._write_page_records(
                project_id=job.pid, company_id="co", file_id=job.ids["AR"], file_hash=md5("AR"),
                page_number=2, fields={}, boilerplate=set(), page_id="p")
        self.after(change, [])

    def test_no_order_of_copies_and_deletions_states_half(self):
        """Every order of three steps: whatever is done, while a copy of each
        PDF is in use the only total stated is the whole one."""
        steps = ("newer", "older", "delete first", "delete last", "aside last")

        async def body(job, order):
            for c in SHEETS:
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

    def refusal(self, *, job="failed", rows=("one", "one"), stored="two", arrived=1, **rec):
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


class TheSentenceNamesNoButton(unittest.TestCase):
    """Not every reader has the button: the screen names it to those who do."""

    def test_the_servers_words(self):
        for said in (drawing_files.changed_sentence(THEN), drawing_files.changed_sentence(None),
                     drawing_files.read_later_sentence(["ST.pdf"])):
            self.assertNotIn("Press", said)
            self.assertRegex(said, r"(were read|were made)\.$")


if __name__ == "__main__":
    unittest.main()
