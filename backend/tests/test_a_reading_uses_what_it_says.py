"""What a reading used is what the app says it used: a file that changes no
drawing refuses no count, a newer version put in place mid-run stores nothing,
old page rows are never opened with another PDF, a file nobody reads holds
nobody, and the screen only tells a person to do what can work."""
from __future__ import annotations

import asyncio
import copy
import sys
import threading
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))

import plan_run_harness as H  # noqa: E402
from plan_run_harness import server  # noqa: E402
import test_a_switch_is_a_redo_log as Q  # noqa: E402
import test_beta_plan_files_followup as F  # noqa: E402

import lib.plan_glyph_pass  # noqa: E402
import lib.plan_page  # noqa: E402
from lib import drawing_files, page_clock, plan_extract, rate_limits, run_queue  # noqa: E402
from lib.plan_walls import COLLECTION as WALLS  # noqa: E402

PERMIT, ADDED, ASIDE, ASIDE2 = b"permit", b"added", b"aside", b"aside2"
PAGES = {**Q.PAGES, PERMIT: 1, ADDED: 1, ASIDE: 1, ASIDE2: 1}


class Reader(Q.Reader):
    """A permit has no sheet number; "OTHER" drawings number their own sheets."""

    async def __call__(self, **kw):
        out = await super().__call__(**kw)
        fields = out["fields"]
        if self.says == "PERMIT":
            fields["sheet_number"], fields["sheet_title"] = None, "BUILDING PERMIT"
        elif self.says == "OTHER" and fields.get("sheet_number"):
            fields["sheet_number"] = fields["sheet_number"].replace("A-1", "A-2")
        return out


def play(body, pages=PAGES):
    # one process plays many readings here: the five-taps limit is not what is tested
    with patch.object(Q, "Reader", Reader), \
            patch.object(rate_limits._COUNTER, "hit", lambda *a, **k: (True, 0, 1)), \
            patch.object(server.auth_rate_limiter, "is_allowed", lambda *a: True):
        Q.play(body, pages)


class _Page:
    def __init__(self, path, n, cache_dir=None):
        self.data = open(path, "rb").read()


def _walls(gate):
    def run_pass(pages, open_page, schedules, door_pages, track="filed", **kw):
        if gate:
            gate[0].set()
            gate[1].wait(20)
        walls = []
        for p in pages:
            pdf = open_page(p).data.decode()
            walls.append(dict({k: p[k] for k in ("project_id", "company_id", "file_id", "file_hash",
                                                 "page_id", "page_number", "sheet_number")},
                              track=track, length_ft=10, from_pdf=pdf))
        return {"rows": [], "walls": walls, "areas": [], "stairs": [], "summary": {"door": {}}}
    return run_pass


def reader_patches(gate=None):
    return [patch.object(lib.plan_page, "PlanPage", _Page),
            patch.object(lib.plan_glyph_pass, "run_pass", _walls(gate))]


async def tap(w, co="co-a"):
    pid = w.cos[co][0]
    return await H.Client().request(f"{co}@t.test", "POST", f"/api/projects/{pid}/plan-glyphs/run")


async def run_ends(w, pid):
    for _ in range(1000):
        job = await run_queue.get(w.db, "read", pid)
        if not job or job.get("status") not in run_queue.ACTIVE:
            return job
        await asyncio.sleep(0.01)
    raise AssertionError("the reading never ended")


async def read_drawings(w):
    pid = w.cos["co-a"][0]
    patches = reader_patches()
    for p in patches:
        p.start()
    try:
        r = await tap(w)
        assert r.json().get("started"), r.text
        job = await run_ends(w, pid)
        assert job["status"] == "done", job
    finally:
        for p in reversed(patches):
            p.stop()


async def arrives(w, data, says, name):
    """A file that was not there before, synced and indexed."""
    pid = w.cos["co-a"][0]
    fid = H.add_file(w.db, w.r2, pid, "co-a", data, name=name)
    w.reader.says = says
    await w.index("co-a", fid=fid, source="dropbox_sync")
    await w.until_idle()
    return fid


class OnlyADrawingThatChangedRefusesTheCounts(unittest.TestCase):

    def after_the_reading(self, change, refused, *, before=None, forget=False):
        async def body(w):
            fid = await Q.first(w)
            pid = w.cos["co-a"][0]
            made = await before(w) if before else None
            await read_drawings(w)
            record = next(d for d in w.db[server.PLAN_READ_FILES].docs if d["project_id"] == pid)
            self.assertTrue(record.get("read_at"))
            self.assertFalse(await server._read_after_counts(pid), "nothing changed yet")
            if forget:
                record.pop("sheets", None)
            await change(w, fid, made)
            self.assertEqual(await server._read_after_counts(pid), refused)
        play(body)

    async def replaced(self, w, fid, _made):
        Q.put(w, "co-a", Q.V2)
        await w.index("co-a", source="dropbox_sync")
        await w.until_idle()

    def test_a_permit(self):
        async def change(w, fid, _made):
            await arrives(w, PERMIT, "PERMIT", "DOB permit.pdf")
        self.after_the_reading(change, False)

    def test_an_identical_copy(self):
        async def change(w, fid, _made):
            await arrives(w, Q.V1, "ONE", "copy of AR.pdf")
        self.after_the_reading(change, False)

    def test_a_set_aside_file_replaced(self):
        async def before(w):
            pid = w.cos["co-a"][0]
            fid = H.add_file(w.db, w.r2, pid, "co-a", ASIDE, name="study.pdf")
            w.file(fid)["drawing_track"] = "ignored"
            w.reader.says = "OTHER"
            await w.index("co-a", fid=fid)
            await w.until_idle()
            return fid

        async def change(w, _fid, aside):
            rec = w.file(aside)
            rec["r2_key"] += "+2"
            rec["content_changed_at"] = datetime.now(timezone.utc)
            w.r2.objects[rec["r2_key"]] = ASIDE2
            await w.index("co-a", fid=aside, source="dropbox_sync")
            await w.until_idle()
        self.after_the_reading(change, False, before=before)

    def test_a_drawing_replaced(self):
        self.after_the_reading(self.replaced, True)

    def test_a_drawing_added(self):
        async def change(w, fid, _made):
            await arrives(w, ADDED, "OTHER", "ST.pdf")
        self.after_the_reading(change, True)

    def test_a_sheet_superseded(self):
        async def change(w, fid, _made):
            await arrives(w, Q.V3, "THREE", "AR rev.pdf")
        self.after_the_reading(change, True)

    def test_a_reading_that_stored_no_set(self):
        """Its sheets are judged by when they were written: a replaced drawing is
        refused as after any reading, and a permit still costs nothing."""
        self.after_the_reading(self.replaced, True, forget=True)

    def test_a_permit_after_a_reading_that_stored_no_set(self):
        async def change(w, fid, _made):
            await arrives(w, PERMIT, "PERMIT", "DOB permit.pdf")
        self.after_the_reading(change, False, forget=True)


class AVersionPutInPlaceDuringAReadingStoresNothing(unittest.TestCase):

    def held_at(self, k):
        """The switch is stopped at its k-th step from the check of the run
        queue to the mark, until a reading has taken its pages. False: the
        switch has no k-th step."""
        reached = []

        async def body(w):
            fid = await Q.first(w)
            pid = w.cos["co-a"][0]
            gate = (threading.Event(), threading.Event())
            steps = {"n": -1, "marked": False, "task": None}

            async def step(name, args):
                if not _inside("_finish_next_reading") or steps["marked"]:
                    return
                if name == run_queue.QUEUE or steps["n"] >= 0:
                    steps["n"] += 1
                    if "switching" in str(args):
                        steps["marked"] = True
                    if steps["n"] == k:
                        reached.append(name)
                        steps["task"] = asyncio.create_task(tap(w))
                        for _ in range(1000):
                            if gate[0].is_set():
                                break
                            await asyncio.sleep(0.01)

            def _inside(fn):
                frame = sys._getframe(1)
                while frame:
                    if frame.f_code.co_name == fn:
                        return True
                    frame = frame.f_back
                return False

            patches = reader_patches(gate)
            for op in ("find_one", "update_one"):
                real = getattr(H.YieldingCollection, op)

                def wrap(real=real):
                    async def run(coll, *a, **kw):
                        await step(coll.name, a)
                        return await real(coll, *a, **kw)
                    return run
                patches.append(patch.object(H.YieldingCollection, op, wrap()))
            real_find = H.YieldingCollection.find

            def find(coll, *a, **kw):
                cur = real_find(coll, *a, **kw)
                to_list = cur.to_list
                if _inside("_finish_next_reading"):
                    async def held(n=None):
                        steps_from = steps["n"]
                        if steps_from >= 0 and not steps["marked"]:
                            steps["n"] += 1
                            if steps["n"] == k:
                                reached.append(coll.name)
                                steps["task"] = asyncio.create_task(tap(w))
                                for _ in range(1000):
                                    if gate[0].is_set():
                                        break
                                    await asyncio.sleep(0.01)
                        return await to_list(n)
                    cur.to_list = held
                return cur
            patches.append(patch.object(H.YieldingCollection, "find", find))
            Q.put(w, "co-a", Q.V2)
            for p in patches:
                p.start()
            try:
                await w.index("co-a", source="dropbox_sync")
                await w.until_idle()
                if not steps["task"]:
                    return
                self.assertTrue(gate[0].is_set(), "the reading did not take its pages")
                Q.in_use(self, w, fid, Q.V2, f"step {k}")
                gate[1].set()
                r = await steps["task"]
                self.assertTrue(r.json().get("started"), r.text)
                job = await run_ends(w, pid)
                self.assertEqual(job["status"], "stopped", f"step {k} {reached}")
                self.assertEqual(w.db[WALLS].docs, [], f"stored from the old drawing, step {k}")
                status = (await H.Client().request(
                    "co-a@t.test", "GET", f"/api/projects/{pid}/plan-glyphs/status")).json()
                last = status["last_result"]
                self.assertEqual(last["result"], "aborted", last)
                self.assertTrue(last["summary"]["newer"].endswith("nothing was saved."), last)
            finally:
                gate[1].set()
                for p in reversed(patches):
                    p.stop()
        play(body)
        return bool(reached)

    def test_at_every_step_between_the_check_and_the_mark(self):
        k = 1       # step 0 is the check of the run queue itself
        while self.held_at(k):
            k += 1
        self.assertGreater(k, 5)

    def test_questions_being_got_ready(self):
        async def body(w):
            fid = await Q.first(w)
            pid = w.cos["co-a"][0]
            row = w.rows(fid)[0]
            page = dict(row, page_id=str(row["_id"]))

            async def items(_pid):
                return ([{"sheet": "A-101.00", "subject": "EF-1", "track": "filed"}],
                        {("filed", "A-101.00"): page}, {})

            async def none(*a, **k):
                return []

            async def pdf(*a, **k):
                return "drawing.pdf"

            def read(*a, **k):      # the newer version lands while the page is read
                for r in w.db["document_page_index"].docs:
                    r["file_hash"] = "newer"
                return {}
            from lib import plan_openings, plan_spot_questions as psq
            with patch.object(server, "_spot_current_items", items), \
                    patch.object(server, "_opening_schedules_for_questions", none), \
                    patch.object(server, "_spot_pdf", pdf), patch.object(server, "_spot_read_page", read), \
                    patch.object(plan_openings, "families", lambda *_a: {"Fans": {"tags": ["EF-1"]}}):
                self.assertTrue(await server._spot_run(pid))
                for _ in range(1000):
                    job = await run_queue.get(w.db, "questions", pid)
                    if job["status"] not in run_queue.ACTIVE:
                        break
                    await asyncio.sleep(0.01)
                self.assertEqual(job["status"], "stopped", job)
                self.assertEqual(w.db[psq.COLLECTION].docs, [])
                got = (await H.Client().request(
                    "co-a@t.test", "GET", f"/api/projects/{pid}/spot-questions")).json()
                self.assertEqual(got["problem"], server._lost_words("newer_drawing", questions=True), got)
        play(body)


def as_the_app_before_left_it(w, fid, data):
    """The newer file stored over the same object, and no copy of the old one."""
    rec = w.file(fid)
    for name in ("read_hash", "read_at", "read_version_at", "read_r2_key"):
        rec.pop(name, None)
    w.r2.objects[rec["r2_key"]] = data
    rec["content_changed_at"] = datetime.now(timezone.utc)


class OldPageRowsAreNeverOpenedWithAnotherPdf(unittest.TestCase):

    def test_while_the_newer_version_is_read(self):
        async def body(w):
            fid = await Q.first(w)
            as_the_app_before_left_it(w, fid, Q.V2)
            w.reader.says = "TWO"
            tapped = []

            async def during(n):
                if not tapped:
                    tapped.append(None)
                    tapped[0] = await tap(w)
            w.reader.before = during
            await w.index("co-a", source="dropbox_sync")
            await w.until_idle()
            self.assertEqual(tapped[0].status_code, 409, tapped[0].text)
            Q.in_use(self, w, fid, Q.V2)
        play(body)

    def test_when_the_newer_version_cannot_be_read(self):
        async def body(w):
            fid = await Q.first(w)
            pid = w.cos["co-a"][0]
            for row in w.db.document_page_index.docs:           # a plan is a sheet titled as one: pages a reading opens
                row["sheet_title"] = f"{row['page_number']}TH FLOOR PLAN"
            as_the_app_before_left_it(w, fid, Q.V2)
            with patch.object(plan_extract, "extract_page", _times_out):
                await w.index("co-a", source="dropbox_sync")
                await w.until_idle()
            self.assertEqual(w.job(fid)["status"], "failed", w.job(fid))
            patches = reader_patches()
            for p in patches:
                p.start()
            try:
                r = await tap(w)
                self.assertFalse(r.json().get("started"), r.text)
                await H.settle()
            finally:
                for p in reversed(patches):
                    p.stop()
            self.assertEqual(w.db[WALLS].docs, [])
            [(_f, state)] = await server._drawing_states(pid, admin=True)
            self.assertNotIn("still use", state["label"])
            self.assertNotIn("still use", await server._drawings_changed_sentence(pid) or "")
        play(body)


class ASyncDoesNotCallTheNewerCopyTheOldOne(unittest.TestCase):

    def test_a_third_version_over_one_not_read(self):
        h = F.Harness()
        h.dropbox = {"/Job/AR.pdf": F.pdf(1)}
        with F.keyed():
            F.sync(h)
            row = h.db.project_files.docs[0]
            h.db["document_page_index"].docs.append(
                {"_id": "p1", "project_id": h.pid, "file_id": str(row["_id"]), "page_number": 1,
                 "file_hash": "the-old-one", "index_version": 3, "page_complete": True})
            row.pop("read_r2_key", None)
            row.update(next_pages=1, next_hash="the-second")    # its copy is the second version
            h.dropbox = {"/Job/AR.pdf": F.pdf(2)}
            F.sync(h)
        self.assertFalse(drawing_files.old_copy_kept(h.db.project_files.docs[0]),
                         h.db.project_files.docs[0].get("read_r2_key"))


async def _times_out(*, image_b64, vlm_call, **kw):
    await vlm_call(image_b64, "x", 16)
    return {"fields": copy.deepcopy(plan_extract.EMPTY_FIELDS),
            "flags": {"title_block": ["call_failed:ReadTimeout:x"]},
            "number_flags": [], "raw_vlm": {}, "vlm_calls": 1}


class AFileNoReadingUsesHoldsNobody(unittest.TestCase):

    def with_a_waiting_file(self, happens, started, status="queued"):
        async def body(w):
            await Q.first(w)
            pid = w.cos["co-a"][0]
            fid = H.add_file(w.db, w.r2, pid, "co-a", ADDED, name="ST.pdf")
            await w.index("co-a", fid=fid)
            w.job(fid)["status"] = status
            happens(w, fid)
            patches = reader_patches()
            for p in patches:
                p.start()
            try:
                r = await tap(w)
                self.assertEqual(r.status_code, 200 if started else 409, r.text)
                if started:
                    await run_ends(w, pid)
            finally:
                for p in reversed(patches):
                    p.stop()
        play(body)

    def test_deleted_while_it_waits(self):
        self.with_a_waiting_file(lambda w, fid: w.file(fid).update(is_deleted=True), True)

    def test_set_aside_while_it_waits(self):
        self.with_a_waiting_file(lambda w, fid: w.file(fid).update(drawing_track="ignored"), True)

    def test_its_row_is_gone(self):
        self.with_a_waiting_file(
            lambda w, fid: w.db.project_files.docs.remove(w.file(fid)), True)

    def test_one_being_read_still_holds(self):
        self.with_a_waiting_file(lambda w, fid: w.file(fid).update(is_deleted=True), False,
                                 status="running")


class TheScreenAsksOnlyForWhatCanWork(unittest.TestCase):

    def test_every_page_out_of_tries(self):
        async def body(w):
            fid = await Q.first(w)
            pid = w.cos["co-a"][0]
            Q.put(w, "co-a", Q.V2)
            with patch.object(plan_extract, "extract_page", _times_out):
                await w.index("co-a", source="dropbox_sync")
                await w.until_idle()
            self.assertEqual(w.job(fid)["status"], "failed", w.job(fid))
            [(_f, state)] = await server._drawing_states(pid, admin=True)
            self.assertNotIn("Press Sync to try them again", state["next_step"])
            self.assertIn("The LeveLog office has been told", state["next_step"])
        play(body)


class ACallThatWentOutIsATry(unittest.TestCase):

    def test_a_timeout_beside_a_refusal(self):
        """While the service answers others it is a try, as before. While it answers nobody (2026-12-26) it is none: the
        sheet waits for the service, and is asked for seldom, for such a call may be billed."""
        for others in (True, False):
            with self.subTest(others_are_answered=others), \
                    patch.object(page_clock.Away, "answered_since", lambda self, call: others):
                self.timeout_beside_a_refusal(others)

    def timeout_beside_a_refusal(self, others):
        class Http:
            calls = 0                           # that went out and may be billed; a refused one is not

            def __init__(self, *a, **k):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *a):
                return False

            async def post(self, *a, **k):
                if "too-slow" in str(k):
                    Http.calls += 1
                    raise httpx.ReadTimeout("slow")
                return await Q.refusing(503)().post()

        async def two_calls(*, image_b64, vlm_call, **kw):
            flags = []
            for prompt in ("too-slow", "refused"):
                try:
                    await vlm_call(image_b64, prompt, 16)
                except Exception as e:
                    flags.append(f"call_failed:{type(e).__name__}:x")
            return {"fields": copy.deepcopy(plan_extract.EMPTY_FIELDS),
                    "flags": {"title_block": flags}, "number_flags": [], "raw_vlm": {}, "vlm_calls": 2}

        async def body(w):
            fid = await Q.first(w)
            Q.put(w, "co-a", Q.V2)
            with patch.object(plan_extract, "extract_page", two_calls), \
                    patch.object(server, "ServerHttpClient", Http):
                await w.index("co-a", source="dropbox_sync")
                await w.until_idle()
            tries = [r["n"] for r in w.db[server.PAGE_TRIES].docs
                     if r["_id"].startswith(fid) and r["_id"].endswith(Q.md5(Q.V2))]
            if others:
                self.assertEqual(len(tries), PAGES[Q.V2])
                self.assertTrue(all(1 <= n <= drawing_files.MAX_TRIES for n in tries), tries)
                self.assertEqual(Http.calls, sum(tries), "every call that went out")
                return
            self.assertEqual(tries, [0] * PAGES[Q.V2])
            self.assertLessEqual(Http.calls, 12 * PAGES[Q.V2])
            waits = [r for r in w.db.document_page_index.docs if r.get("waits_for") == server.SERVICE_WAIT]
            self.assertEqual(len(waits), PAGES[Q.V2])
        play(body)


if __name__ == "__main__":
    unittest.main()
