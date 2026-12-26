"""A new version of a drawing takes the old one's place as a redo log: before
the mark the old version is complete, after it every step can be repeated, and
whatever stops it holds its own project and nobody else's.

The fake database holds production's unique indexes. Start states are those the
app before this one left (it replaced pages in place)."""
from __future__ import annotations

import asyncio
import copy
import hashlib
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))

import plan_run_harness as H  # noqa: E402
from plan_run_harness import server  # noqa: E402
import test_a_reading_ends_and_new_drawings_never_mix as W  # noqa: E402

from lib import drawing_files, page_clock, plan_extract  # noqa: E402
from quick_away import quick_away  # noqa: E402

V1, V2, V3, B1 = b"v1", b"v2", b"v3", b"b1"
PAGES = {V1: 3, V2: 4, V3: 2, B1: 2}
SAYS = {V1: "ONE", V2: "TWO", V3: "THREE", B1: "OTHER"}


def md5(data):
    return hashlib.md5(data).hexdigest()


class Reader(W.Reader):
    """What the model says depends on the file; like the real extractor it
    swallows a call that fails."""

    def __init__(self):
        super().__init__()
        self.world = None

    async def __call__(self, *, image_b64, vlm_call, **kw):
        fields, flags = copy.deepcopy(plan_extract.EMPTY_FIELDS), {}
        n = int(__import__("base64").b64decode(image_b64).decode().split("-")[1])
        if self.before:
            await self.before(n)
        try:
            await vlm_call(image_b64, "x", 16)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            flags = {"title_block": [f"call_failed:{type(e).__name__}:x"]}
        else:
            self.read.append((self.says, n))
            fields["sheet_title"] = f"{self.says} {n}"
            fields["sheet_number"] = f"A-{100 + n}.00"
        return {"fields": fields, "flags": flags, "number_flags": [], "raw_vlm": {}, "vlm_calls": 1}


def refusing(status):
    """The provider, refusing every call. None: it cannot be reached."""
    class _Resp:
        status_code, headers, text = status, {}, "no"

        def json(self):
            return {}

    class _Http:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, *a, **k):
            if status is None:
                raise httpx.ConnectError("no route")
            return _Resp()
    return _Http


class Death:
    """The process stops before or after its k-th write and writes no more."""

    WRITES = ("insert_one", "insert_many", "update_one", "update_many",
              "find_one_and_update", "delete_one", "delete_many")

    def __init__(self, k=None, after=False):
        self.k, self.after, self.n, self.dead, self.where = k, after, 0, False, None

    def patches(self):
        out = []
        for name in self.WRITES:
            real = getattr(H.YieldingCollection, name)

            def wrapped(real=real, name=name):
                async def write(coll, *a, **kw):
                    if self.dead:
                        raise asyncio.CancelledError()
                    self.n += 1
                    die = self.n == self.k
                    if die:
                        self.where = (coll.name, name)
                    if die and not self.after:
                        self.dead = True
                        raise asyncio.CancelledError()
                    got = await real(coll, *a, **kw)
                    if die:
                        self.dead = True
                        raise asyncio.CancelledError()
                    return got
                return write
            out.append(patch.object(H.YieldingCollection, name, wrapped()))
        return out


def play(body, pages=PAGES, env=None):
    reader = Reader()

    async def quick(*a, **k):
        return None
    with W.world(pages, env) as w, patch.object(plan_extract, "extract_page", reader), \
            patch.object(plan_extract, "sleep", quick, create=True), \
            patch.object(page_clock, "SERVICE", quick_away(give_up=120.0)):
        # an outage of a few asks, not of an hour of them: each is a few writes, and a life is lived once for every write
        w.reader = reader

        async def main():
            try:
                await body(w)
            finally:
                await H.die(w.db)
        asyncio.run(main())


async def first(w, co="co-a", data=V1):
    w.reader.says = SAYS[data]
    _pid, fid = w.company(co, data)
    await w.index(co)
    await w.until_idle()
    return fid


def put(w, co, data):
    """A new version arrives: the row names the new object."""
    _pid, fid = w.cos[co]
    rec = w.file(fid)
    rec["r2_key"] = f"{rec['r2_key']}+{data.decode()}"
    rec["content_changed_at"] = datetime.now(timezone.utc)
    w.r2.objects[rec["r2_key"]] = data
    w.reader.says = SAYS[data]


def titles(w, fid):
    return [r.get("sheet_title") for r in w.rows(fid)]


def all_of(data):
    return [f"{SAYS[data]} {n}" for n in range(1, PAGES[data] + 1)]


def in_use(test, w, fid, data, note="", *, waiting=False):
    """Exactly one version in use: all its pages, its own PDF."""
    rows, rec = w.rows(fid), w.file(fid)
    test.assertEqual(titles(w, fid), all_of(data), note)
    test.assertEqual([r["page_number"] for r in rows], list(range(1, PAGES[data] + 1)), note)
    test.assertEqual({r.get("file_hash") for r in rows}, {md5(data)}, note)
    key = rec.get("read_r2_key") or rec.get("r2_key")
    test.assertEqual(w.r2.objects.get(key), data, f"the PDF behind the pages {note}")
    test.assertNotIn("switching", rec, note)
    test.assertNotIn("switch_error", rec, note)
    if not waiting:      # `waiting`: a version that could not be read is still to try
        test.assertEqual(w.rows(drawing_files.next_id(fid)), [], note)


class TheFakeHoldsProductionsIndexes(unittest.TestCase):

    def test_two_rows_for_one_page_are_refused(self):
        async def body(w):
            pages = w.db["document_page_index"]
            await pages.insert_one({"file_id": "f", "page_number": 1})
            with self.assertRaises(Exception):
                await pages.insert_one({"file_id": "f", "page_number": 1})
            await pages.insert_one({"file_id": "g", "page_number": 1})
            with self.assertRaises(Exception):
                await pages.update_one({"file_id": "g"}, {"$set": {"file_id": "f"}})
        play(body)


def as_before_this_app(w, fid, new, read, pages_total):
    """What the app before this one left: pages replaced IN PLACE up to `read`,
    the later rows still the old content, and no read_* on the file row."""
    rows = {r["page_number"]: r for r in w.rows(fid)}
    docs = w.db["document_page_index"].docs
    for n in range(1, read + 1):
        row = rows.get(n)
        if row is None:
            row = copy.deepcopy(rows[1])
            row.pop("_id")
            docs.append(row)
            row["_id"] = f"old-{fid}-{n}"
            row["page_number"] = n
        row.update(file_hash=md5(new), sheet_title=f"{SAYS[new]} {n}",
                   sheet_number=f"A-{100 + n}.00")
    rec = w.file(fid)
    for name in ("read_hash", "read_at", "read_version_at", "read_r2_key"):
        rec.pop(name, None)
    rec["page_count"] = pages_total
    w.db["plan_page_tries"].docs.clear()


class FilesTheAppBeforeThisOneLeftMixed(unittest.TestCase):

    def run_from(self, new, read, job_status):
        async def body(w):
            fid = await first(w)
            other = await first(w, "co-b", B1)
            put(w, "co-a", new)
            as_before_this_app(w, fid, new, read, PAGES[new])
            job = w.job(fid)
            job["status"] = job_status
            if job_status == "running":
                job.update(lease_until=datetime.now(timezone.utc) - timedelta(seconds=1),
                           worker="gone")
            else:
                await w.index("co-a", source="reindex_all")
            put_says = SAYS[new]
            w.reader.says = put_says
            await w.until_idle()
            for _ in range(3):
                await H.tick()
                await w.until_idle()
            in_use(self, w, fid, new)
            self.assertEqual(w.job(fid)["status"], "done", w.job(fid))
            # nobody else's work waits behind it
            w.reader.says = "OTHER"
            await w.index("co-b", source="reindex_all")
            await server._mark_for_rereading(other)
            await w.until_idle()
            in_use(self, w, other, B1)
        play(body)

    def test_replaced_by_a_shorter_file(self):
        self.run_from(V3, 2, "done")

    def test_a_replacement_a_deploy_cut_half_way(self):
        self.run_from(V2, 2, "running")


class AProviderThatDoesNotAnswerIsNoTry(unittest.TestCase):

    def outage(self, status):
        async def body(w):
            fid = await first(w)
            pid = w.cos["co-a"][0]
            put(w, "co-a", V2)
            with patch.object(server, "ServerHttpClient", refusing(status)):
                await w.index("co-a", source="dropbox_sync")
                await w.until_idle()
            in_use(self, w, fid, V1, "switched to a version nobody could read", waiting=True)
            w.reader.says = "TWO"
            await w.index("co-a", source="reindex_document", resume=True)
            await w.until_idle()
            in_use(self, w, fid, V2, "a deliberate retry after the outage")
            self.assertEqual(w.job(fid)["status"], "done")
        play(body)

    def test_it_cannot_be_reached(self):
        self.outage(None)

    def test_it_is_down(self):
        self.outage(503)

    def test_the_account_is_out_of_money(self):
        self.outage(402)

    def test_it_is_busy(self):
        self.outage(429)

    def test_a_version_no_page_of_which_is_read_never_takes_the_place(self):
        async def body(w):
            fid = await first(w)
            put(w, "co-a", V2)
            w.reader.says = "TWO"

            async def unreadable(*, image_b64, vlm_call, **kw):
                await vlm_call(image_b64, "x", 16)
                return {"fields": copy.deepcopy(plan_extract.EMPTY_FIELDS),
                        "flags": {"title_block": ["call_failed:ReadTimeout:x"]},
                        "number_flags": [], "raw_vlm": {}, "vlm_calls": 1}
            with patch.object(plan_extract, "extract_page", unreadable):
                await w.index("co-a", source="dropbox_sync")
                await w.until_idle()
            in_use(self, w, fid, V1, waiting=True)
            self.assertEqual(w.job(fid)["status"], "failed", w.job(fid))
            state = drawing_files.read_state(w.file(fid), w.job(fid), 3)
            self.assertNotIn("not in these numbers", state["label"].lower())
            self.assertTrue(state.get("earlier"), state)
            self.assertNotEqual(state["state"], "read", state)
            # and a person can have it read again
            pid = w.cos["co-a"][0]
            r = await H.Client().request("co-a@t.test", "POST", f"/api/projects/{pid}/reindex-document",
                                         json={"file_id": fid})
            self.assertEqual(r.status_code, 200, r.text)
            await w.until_idle()
            in_use(self, w, fid, V2, "a deliberate re-index starts again")
        play(body)


#: (content that arrives or None, the provider's answer during it, what must be in use after)
LIFE = ((V2, 200, V2), (V3, 503, V2), (None, 200, V3), (V1, 200, V1))


class StoppedBeforeAndAfterEveryWriteOfAWholeLife(unittest.TestCase):
    """upload, replace, a third version during an outage, the provider back,
    version 1 put back: one process is stopped at one write; a new one runs."""

    def life(self, death, two=False):
        problems = []

        async def run_out(w):
            if two:         # a deploy: two processes take work at once
                async def one(name):
                    job = await server._claim_plan_index_job(name)
                    if job:
                        await server._run_plan_index_job(job, name)
                for _ in range(20):
                    w.due()
                    got = await asyncio.gather(one("w1"), one("w2"), return_exceptions=True)
                    for e in got:
                        if isinstance(e, BaseException) and not isinstance(e, asyncio.CancelledError):
                            raise e
                    if death.dead or all(j["status"] != "queued" for j in w.db[server.PLAN_INDEX_JOBS].docs):
                        break
            await w.until_idle()
            await H.settle(20)

        async def step(w, act):
            try:
                await act()
                await run_out(w)
                await server._run_tick()
                await H.settle(20)
                await run_out(w)
            except asyncio.CancelledError:
                pass
            if death.dead:
                await H.die(w.db)
                death.dead, death.k = False, None
                H.age_leases(w.db)
                await act()             # what was asked is asked again
                for _ in range(3):
                    await H.tick()
                    await run_out(w)

        async def body(w):
            fid = await first(w)
            other = await first(w, "co-b", B1)
            patches = death.patches()
            for p in patches:
                p.start()
            try:
                for n, (data, status, after) in enumerate(LIFE):
                    if data is not None:
                        put(w, "co-a", data)
                    else:
                        w.reader.says = SAYS[after]

                    async def act(data=data, status=status, after=after):
                        source = "dropbox_sync" if data is not None else "reindex_document"
                        if status != 200:
                            with patch.object(server, "ServerHttpClient", refusing(status)):
                                await w.index("co-a", source=source)
                                await run_out(w)
                        else:
                            await w.index("co-a", source=source)
                    await step(w, act)
                    in_use(self, w, fid, after, f"step {n}, stopped at {death.where}",
                           waiting=status != 200)
                    in_use(self, w, other, B1, f"the other company, step {n}, {death.where}")
            finally:
                for p in reversed(patches):
                    p.stop()
            counted = {}
            for said in w.reader.read:
                counted[said] = counted.get(said, 0) + 1
            # version 1 is read twice in a life: when it arrives and when it is put back
            for (says, page), times in counted.items():
                if times > (6 if says == "ONE" else 3):
                    problems.append((says, page, times))
            self.assertEqual(problems, [], f"paid too often, stopped at {death.where}")
        play(body)

    def test_nothing_stops_it(self):
        self.life(Death())

    def test_two_processes(self):
        self.life(Death(), two=True)

    def test_every_write(self):
        count = Death()
        self.life(count)
        self.assertGreater(count.n, 60)
        failed = []
        for k in range(1, count.n + 1):
            for after in (False, True):
                death = Death(k, after)
                try:
                    self.life(death)
                except Exception as e:
                    failed.append((k, "after" if after else "before", death.where, str(e)[:300]))
                if os.environ.get("SWEEP_LOG"):
                    with open(os.environ["SWEEP_LOG"], "a", encoding="utf-8") as fh:
                        fh.write(f"{k}/{count.n} {after} {death.where} {failed[-1][3] if failed and failed[-1][0] == k else 'ok'}\n")
            if len(failed) >= 8:
                break
        self.assertEqual(failed[:5], [], f"{len(failed)} of {2 * count.n} stops")


class AThirdVersionAndAnOlderServer(unittest.TestCase):

    def test_a_third_version_arriving_while_the_second_is_read(self):
        async def body(w):
            fid = await first(w)
            put(w, "co-a", V2)
            later = []

            async def arrives(n):
                if n == 2 and not later:
                    later.append(True)
                    put(w, "co-a", V3)
                    await w.index("co-a", source="dropbox_sync")
            w.reader.before = arrives
            await w.index("co-a", source="dropbox_sync")
            job = await server._claim_plan_index_job("w")
            await server._run_plan_index_job(job, "w")
            self.assertEqual(titles(w, fid), all_of(V1), "switched to a version whose PDF is gone")
            w.reader.before, w.reader.says = None, "THREE"
            await w.until_idle()
            in_use(self, w, fid, V3)
        play(body)

    def test_pages_an_older_server_read_over_a_kept_copy_open_the_newer_pdf(self):
        async def body(w):
            fid = await first(w)
            pid = w.cos["co-a"][0]
            old_key = w.file(fid)["r2_key"]
            put(w, "co-a", V2)
            w.file(fid).update(read_r2_key=old_key, read_hash=md5(V1))
            _raw, files, _live = await server._glyph_inputs(pid)
            self.assertEqual(files[fid]["r2_key"], old_key, "the kept copy is the one in use")
            for row in w.rows(fid):                    # the older server, in place
                row["file_hash"] = md5(V2)
            _raw, files, _live = await server._glyph_inputs(pid)
            self.assertEqual(files[fid]["r2_key"], w.file(fid)["r2_key"])
        play(body)


class ASwitchThatCannotFinishHoldsNobodyElse(unittest.TestCase):

    def test_it_is_said_alerted_and_the_other_company_goes_on(self):
        async def body(w):
            fid = await first(w)
            pid = w.cos["co-a"][0]
            other = await first(w, "co-b", B1)
            put(w, "co-a", V2)
            real = server._supersede_plan_pages

            async def broken(project_id, *a, **k):
                if project_id == pid:
                    raise RuntimeError("cannot")
                return await real(project_id, *a, **k)
            with patch.object(server, "_supersede_plan_pages", broken):
                await w.index("co-a", source="dropbox_sync")
                await w.until_idle(400)
                self.assertIn("switching", w.file(fid))
                with self.assertRaises(Exception):
                    await server._live_plan_file_ids(pid)
                state = drawing_files.read_state(w.file(fid), w.job(fid), 4)
                self.assertEqual(state["state"], "failed", state)
                self.assertIn("could not finish", state["label"])
                self.assertTrue(w.db["plan_alerts"].docs)
                w.reader.says = "OTHER"
                await server._mark_for_rereading(other)
                await w.index("co-b", source="reindex_all")
                await w.until_idle(400)
                await H.tick()
                in_use(self, w, other, B1)
                self.assertEqual(w.job(other)["status"], "done")
            await server._finish_switches(pid)
            in_use(self, w, fid, V2)
        play(body)

    def test_a_run_whose_readiness_check_fails_frees_the_slot(self):
        async def body(w):
            from lib import run_queue
            await run_queue.reserve(w.db, "read", "p-bad", by="a")
            await run_queue.reserve(w.db, "read", "p-good", by="b")

            async def ready(job):
                if job["project_id"] == "p-bad":
                    raise RuntimeError("broken")
                return True
            got = await run_queue.claim_next(w.db, "me", "slot:0", "read", ready)
            self.assertEqual(got and got["project_id"], "p-good")
        play(body)


class ALookThatFailsRemovesNothing(unittest.TestCase):

    def test_copying_an_identical_file(self):
        async def body(w):
            fid = await first(w)
            pid = w.cos["co-a"][0]
            pages = w.db["document_page_index"]

            def fail(*a, **k):
                raise RuntimeError("the database did not answer")
            with patch.object(pages, "find", fail):
                self.assertFalse(await server._copy_twin_pages(
                    pid, "co-a", fid, "AR.pdf", md5(V1), "architectural"))
            self.assertEqual(titles(w, fid), all_of(V1))
        play(body)


class TheSecondDrawingAndThePicture(unittest.TestCase):

    def test_counts_made_before_a_file_was_read_are_no_building_count(self):
        from lib import plan_search
        since = {"record_type": "set_health", "kind": plan_search.READ_AFTER_COUNTS}
        row = {"record_type": "set_health", "kind": "other"}
        census = {"record_type": plan_search.GLYPH_CENSUS, "kind": "refusals", "count": 0}
        self.assertTrue(plan_search.glyph_book([census, row]).refusals_complete)
        self.assertFalse(plan_search.glyph_book([census, since]).refusals_complete)

    def test_a_picture_is_never_cached_from_another_content(self):
        async def body(w):
            fid = await first(w)
            rec = w.file(fid)
            w.r2.objects[rec["r2_key"]] = V2          # replaced under the same key
            files = {fid: {"r2_key": rec["r2_key"]}}
            cached = Path(__import__("tempfile").gettempdir()) / "levelog-spot-pdfs" / f"{md5(V1)}.pdf"
            cached.unlink(missing_ok=True)
            with self.assertRaises(FileNotFoundError):
                await server._spot_pdf(files, fid, md5(V1))
            w.r2.objects[rec["r2_key"]] = V1
            self.assertTrue(await server._spot_pdf(files, fid, md5(V1)))
        play(body)


class WhatAPersonIsTold(unittest.TestCase):

    def rec(self, **kw):
        then = datetime(2026, 12, 1, tzinfo=timezone.utc)
        return {"name": "AR.pdf", "r2_key": "k", "read_hash": "h", "read_at": then,
                "read_version_at": then, "content_changed_at": then, **kw}

    def test_a_failed_replacement_is_not_called_absent(self):
        later = datetime(2026, 12, 9, tzinfo=timezone.utc)
        for bad in ({"read_problem": "damaged"}, {"copy_failed": True}):
            got = drawing_files.read_state(self.rec(content_changed_at=later, **bad), None, 3)
            self.assertEqual((got["state"], got.get("earlier"), got.get("in_numbers")),
                             ("failed", True, True), got)

    def test_a_failed_job_waits_for_nothing(self):
        job = {"status": "failed"}
        got = drawing_files.read_state(self.rec(index_status={"state": drawing_files.WAITING}), job, 2, unopened=1)
        self.assertEqual(got["state"], "failed", got)

    def test_a_waiting_file_is_not_left_out_on_purpose(self):
        files = [{"_id": "f", "name": "AR.pdf", "r2_key": "k",
                  "index_status": {"state": drawing_files.WAITING}}]
        self.assertTrue(drawing_files.set_changed(files, read_files={})[0])

    def test_a_newer_version_not_read_yet_does_not_ask_for_a_reading(self):
        files = [{"_id": "f", "name": "AR.pdf", "r2_key": "k2", "next_pages": 3}]
        identity = {"f": drawing_files.file_identity({**files[0], "r2_key": "k"})}
        self.assertFalse(drawing_files.set_changed(files, read_files=identity)[0])

    def test_no_estimate_once_the_expected_time_has_passed(self):
        async def body(w):
            w.db[server.GLYPH_PASS_RUNS].docs.append(
                {"_id": "p", "project_id": "p", "result": "ok", "duration_s": 100.0})
            line = {"running": [{"kind": "read", "project_id": "p", "company_id": "co",
                                 "started_at": datetime.now(timezone.utc) - timedelta(seconds=500)}],
                    "before": []}
            self.assertIsNone(await server._run_wait_estimate(line, "co"))
        play(body)


if __name__ == "__main__":
    unittest.main()
