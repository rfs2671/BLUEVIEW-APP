"""A reading, and a question preparation, is judged only by the pages it really
used: nothing that happens to another file while it runs throws it away; a page
it used that was replaced or deleted does, and the person is told which."""
from __future__ import annotations

import ast
import asyncio
import itertools
import logging
import sys
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import plan_run_harness as H  # noqa: E402
from plan_run_harness import server  # noqa: E402
import test_a_reading_uses_what_it_says as T  # noqa: E402
import test_a_switch_is_a_redo_log as Q  # noqa: E402
import test_beta_plan_files_followup as F  # noqa: E402

import lib.plan_glyph_pass  # noqa: E402
import lib.plan_page  # noqa: E402
from lib import drawing_files, plan_derive, plan_only, plan_pass_progress, plan_sheet_roles  # noqa: E402
from lib import plan_clash, plan_openings, plan_plumbing_fixtures, plan_set_health, plan_sleeve_store, plan_sleeves, plan_stacks, plan_structural  # noqa: E402
from lib import run_queue  # noqa: E402
from lib.plan_walls import COLLECTION as WALLS  # noqa: E402

BACKEND = Path(__file__).resolve().parents[1]
now = lambda: datetime.now(timezone.utc)  # noqa: E731


def reading(gate, also=()):
    """The pass, reading the architectural sheets (and the pages titled `also`):
    a wall and a symbol on each."""
    def run_pass(pages, open_page, schedules, door_pages, track="filed", **kw):
        gate[0].set()
        gate[1].wait(20)
        walls, rows = [], []
        for p in pages:
            if str(p["sheet_number"] or "").startswith("A") or p["sheet_title"] in also:
                open_page(p)
                of = {k: p[k] for k in ("project_id", "company_id", "file_id", "file_hash",
                                        "page_id", "page_number", "sheet_number")}
                walls.append(dict(of, track=track, length_ft=10))
                rows.append(dict(of, record_type="glyph", payload={"track": track}))
        return {"rows": rows, "walls": walls, "areas": [], "stairs": [], "summary": {"door": {}}}
    return run_pass


async def _delete(w, fid):
    r = await H.Client().request("co-a@t.test", "DELETE", f"/api/projects/{w.cos['co-a'][0]}/files/{fid}")
    assert r.status_code == 200, r.text


def _room(gb):
    """The machine as it is (None), or one with this much memory left. With room for a second reader the clash and the
    sleeve drawing are handed their files and read them apart; without it they are read in the web server's own thread.
    What a reading used must not depend on it. (The second reader is a thread here: its work is the same.)"""
    if gb is None:
        return []
    return [patch.object(plan_set_health, "_memory_headroom_bytes", lambda *a: gb << 30),
            patch.object(plan_set_health, "_make_pool", lambda n: ThreadPoolExecutor(n)),
            patch.object(plan_set_health, "_stop_pool", lambda pool, fine: pool.shutdown())]


def during_a_reading(test, happens, *, before=None, also=(), sleeves=None):
    """What one reading ended with when `happens` came while it ran:
    (last_result, walls stored, World facts). `sleeves`: what the sleeve drawing's own process says it used,
    given (the drawing's file id, the other's, World)."""
    got = {}

    async def body(w):
        fid = await Q.first(w)
        pid = w.cos["co-a"][0]
        other = await T.arrives(w, T.PERMIT, "PERMIT", "DOB permit.pdf")
        extra = await before(w) if before else None
        gate = (threading.Event(), threading.Event())
        patches = [patch.object(lib.plan_page, "PlanPage", T._Page),
                   patch.object(lib.plan_glyph_pass, "run_pass", reading(gate, also)), *_room(test.ROOM)]
        if sleeves:
            async def make(*_a, **_k):
                return {"docs": [], **sleeves(w, fid, other if extra is None else extra)}
            patches.append(patch.object(plan_sleeve_store, "make", make))
        for p in patches:
            p.start()
        try:
            r = await T.tap(w)
            test.assertTrue(r.json().get("started"), r.text)
            for _ in range(1000):
                if gate[0].is_set():
                    break
                await asyncio.sleep(0.01)
            test.assertTrue(gate[0].is_set())
            await happens(w, fid, other if extra is None else extra)
            gate[1].set()
            await T.run_ends(w, pid)
            st = (await H.Client().request(
                "co-a@t.test", "GET", f"/api/projects/{pid}/plan-glyphs/status")).json()
            got.update(last=st["last_result"], walls=len(w.db[WALLS].docs),
                       refuses=await server._read_after_counts(pid))
        finally:
            gate[1].set()
            for p in reversed(patches):
                p.stop()
    T.play(body)
    return got


class AnotherFileNeverThrowsTheReadingAway(unittest.TestCase):
    ROOM = None

    def kept(self, happens, **kw):
        got = during_a_reading(self, happens, **kw)
        self.assertEqual((got["last"]["result"], got["walls"]), ("ok", Q.PAGES[Q.V1]), got["last"])
        return got

    async def waiting(self, w):
        pid = w.cos["co-a"][0]
        fid = H.add_file(w.db, w.r2, pid, "co-a", T.ASIDE, name="study.pdf")
        w.reader.says = "PERMIT"
        await w.index("co-a", fid=fid)
        w.file(fid)["is_deleted"] = True
        return fid

    def test_a_permit_deleted(self):
        async def happens(w, _fid, other):
            await _delete(w, other)
        self.kept(happens)

    def test_a_permit_replaced(self):
        async def happens(w, _fid, other):
            for r in w.rows(other):
                r["file_hash"] = "newer"
        self.kept(happens)

    def test_a_permit_read_again(self):
        async def happens(w, _fid, other):
            w.job(other).update(status="running", started_at=now(), lease_until=now() + timedelta(hours=1))
        self.kept(happens)

    def test_a_file_that_arrives(self):
        for status in ("queued", "running", "done", "cancelled", "failed"):
            async def happens(w, _fid, _other):
                pid = w.cos["co-a"][0]
                w.db[server.PLAN_INDEX_JOBS].docs.append({
                    "_id": str(H.add_file(w.db, w.r2, pid, "co-a", T.ASIDE, name="new.pdf")),
                    "project_id": pid, "file_name": "new.pdf", "status": status, "enqueued_at": now(),
                    "started_at": None if status == "queued" else now()})
            with self.subTest(status):
                self.kept(happens)

    def test_a_deleted_file_whose_job_runs_meanwhile(self):
        async def happens(w, _fid, _other):
            await H.drain_index()
        self.kept(happens, before=self.waiting)

    def test_a_file_set_aside(self):
        async def happens(w, _fid, other):
            w.file(other)["drawing_track"] = "ignored"
        self.kept(happens)

    def test_a_copy_added_and_read(self):
        """The reading is kept. The copy's pages take the place of those it
        counted on, so its counts are not stated until the next one."""
        async def happens(w, _fid, _other):
            await T.arrives(w, Q.V1, "ONE", "copy of AR.pdf")
        self.assertTrue(self.kept(happens)["refuses"])

    def test_nothing_else_refuses_the_counts(self):
        async def happens(w, _fid, other):
            await _delete(w, other)
        self.assertFalse(self.kept(happens)["refuses"])

    def test_a_drawing_added_is_kept_but_refuses_the_counts(self):
        async def happens(w, _fid, _other):
            await T.arrives(w, T.ADDED, "OTHER", "ST.pdf")
        self.assertTrue(self.kept(happens)["refuses"], "a sheet these counts were not made from")

    def test_the_drawing_itself_only_waiting_to_be_read_again(self):
        async def happens(w, fid, _other):
            w.job(fid).update(status="queued", enqueued_at=now(), started_at=None)
        self.kept(happens)


class AnotherFileNeverThrowsItAwayWithRoomForASecondReader(AnotherFileNeverThrowsTheReadingAway):
    ROOM = 64


class AnotherFileNeverThrowsItAwayWithNoRoom(AnotherFileNeverThrowsTheReadingAway):
    ROOM = 0


class AUsedPageThatWentSavesNothing(unittest.TestCase):
    ROOM = 64

    REPLACED = "A newer version of a drawing was put in place while the drawings were being read, so nothing was saved."
    DELETED = "A drawing was deleted while the drawings were being read, so nothing was saved."

    def thrown(self, happens, said, result="aborted", **kw):
        got = during_a_reading(self, happens, **kw)
        self.assertEqual((got["last"]["result"], got["walls"]), (result, 0), got["last"])
        self.assertEqual(got["last"]["summary"].get("reason"), said)

    def test_deleted(self):
        async def happens(w, fid, _other):
            await _delete(w, fid)
        self.thrown(happens, self.DELETED)

    def test_deletion_half_done(self):
        async def happens(w, fid, _other):          # the pages go first, the file row last
            await w.db["document_page_index"].delete_many({"file_id": fid})
        self.thrown(happens, self.DELETED)

    def test_marked_deleted(self):
        async def happens(w, fid, _other):
            w.file(fid)["is_deleted"] = True
        self.thrown(happens, self.DELETED)

    def test_replaced(self):
        async def happens(w, fid, _other):
            for r in w.rows(fid):
                r["file_hash"] = "newer"
        self.thrown(happens, self.REPLACED)

    def test_replaced_with_no_copy_kept_before_it_was_opened(self):
        async def happens(w, fid, _other):
            rec = w.file(fid)
            w.r2.objects.pop(rec["r2_key"])
            rec.update(r2_key=rec["r2_key"] + "+2", read_r2_key=None)
        self.thrown(happens, self.REPLACED)

    def test_one_of_each(self):
        async def before(w):
            return await T.arrives(w, T.ADDED, "OTHER", "ST.pdf")

        async def happens(w, fid, other):
            await _delete(w, other)
            for r in w.rows(fid):
                r["file_hash"] = "newer"
        self.thrown(happens, "A newer version of a drawing was put in place and a drawing was deleted "
                             "while the drawings were being read, so nothing was saved.", before=before)

    def test_a_page_it_only_opened(self):
        async def happens(w, _fid, other):
            await _delete(w, other)
        self.thrown(happens, self.DELETED, also=("BUILDING PERMIT",))

    def test_a_page_only_the_sleeve_drawing_opened(self):
        async def happens(w, _fid, other):
            await _delete(w, other)
        self.thrown(happens, self.DELETED, sleeves=lambda w, _fid, other: {"opened": [self.page]},
                    before=self.page_of_the_permit)

    async def page_of_the_permit(self, w):
        """The permit there from the start, and its page's id, which the deletion takes with it."""
        (fid,) = {r["file_id"] for r in w.db["document_page_index"].docs if r["file_name"] == "DOB permit.pdf"}
        self.page = str(w.rows(fid)[0]["_id"])
        return fid

    def test_a_file_only_the_sleeve_drawing_wanted(self):
        async def happens(w, _fid, other):
            rec = w.file(other)
            w.r2.objects.pop(rec["r2_key"])
            rec.update(r2_key=rec["r2_key"] + "+2", read_r2_key=None)
        self.thrown(happens, self.REPLACED, sleeves=lambda w, _fid, other: {"opened": [], "unfetched": [str(other)]})

    def test_read_again_in_place(self):
        async def happens(w, fid, _other):
            w.job(fid).update(status="running", started_at=now(), lease_until=now() + timedelta(hours=1))
        self.thrown(happens, "AR.pdf was read again while the drawings were being read, so nothing was saved.",
                    result=plan_pass_progress.ABORTED)


class AWarningAboutALostPageIsNotKept(unittest.TestCase):

    def test_only_that_one(self):
        tracks = [("filed", [{"_id": "a", "sheet_number": "A-101.00"},
                             {"_id": "b", "sheet_number": None, "file_name": "permit.pdf", "page_number": 2}])]
        items = [{"kind": "x", "sheet": "A-101.00"}, {"kind": "x", "sheet": "permit.pdf p2"},
                 {"kind": "y", "sheet": None, "places": [{"sheet": "permit.pdf p2"}]}, {"kind": "z", "sheet": None}]
        kept = server._without_lost_pages(items, tracks, {"b": "deleted_drawing"})
        self.assertEqual([h["kind"] for h in kept], ["x", "z"])
        self.assertEqual(server._without_lost_pages(items, tracks, {}), items)
        self.assertEqual(len(server._without_lost_pages(items[1:2], tracks, {"b": "deleted_drawing"})), 1)


class TheQuestionsAreJudgedTheSame(unittest.TestCase):

    def prepared(self, happens):
        """(the job, what is stored, the problem shown) when `happens` came
        while a page of the questions was read."""
        got = {}

        async def body(w):
            fid = await Q.first(w)
            pid = w.cos["co-a"][0]
            other = await T.arrives(w, T.PERMIT, "PERMIT", "DOB permit.pdf")
            row = w.rows(fid)[0]
            page = dict(row, page_id=str(row["_id"]))

            async def items(_pid):
                return ([{"sheet": "A-101.00", "subject": "EF-1", "track": "filed"}],
                        {("filed", "A-101.00"): page}, {})

            async def none(*a, **k):
                return []

            async def pdf(*a, **k):
                return "drawing.pdf"

            def read(*a, **k):
                happens(w, fid, other)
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
                shown = (await H.Client().request(
                    "co-a@t.test", "GET", f"/api/projects/{pid}/spot-questions")).json()
            got.update(job=job["status"], stored=len(w.db[psq.COLLECTION].docs), problem=shown.get("problem"))
        T.play(body)
        return got

    @staticmethod
    def gone(w, fid):
        w.db["document_page_index"].docs[:] = [
            r for r in w.db["document_page_index"].docs if r["file_id"] != fid]
        w.db.project_files.docs.remove(w.file(fid))

    def test_its_drawing_deleted(self):
        got = self.prepared(lambda w, fid, other: self.gone(w, fid))
        self.assertEqual((got["job"], got["stored"]), ("stopped", 0), got)
        self.assertEqual(got["problem"], "A drawing was deleted while the questions were being got ready, "
                                         "so nothing was saved.")

    def test_its_drawing_replaced(self):
        def happens(w, fid, other):
            for r in w.rows(fid):
                r["file_hash"] = "newer"
        got = self.prepared(happens)
        self.assertEqual((got["job"], got["stored"]), ("stopped", 0), got)
        self.assertEqual(got["problem"], "A newer version of a drawing was put in place while the questions "
                                         "were being got ready, so nothing was saved.")

    def test_another_file_deleted(self):
        got = self.prepared(lambda w, fid, other: self.gone(w, other))
        self.assertEqual((got["job"], got["stored"]), ("done", 1), got)


# invented numbers and titles, every pair of them
NUMBERS = (None, "", "A-101.00", "A-201.00", "A-601", "A1.02", "A.1.02", "102", "M-103.00", "M-001.00", "M101",
           "M1.01", "MH-2", "MEP-1", "H-102", "H102", "ME-104", "P-206.00", "P-400.00", "E-101.00", "S-101.00",
           "FA-007.00", "SP-101.00", "Z-001.00", "T-001.00", "DOB-1")
TITLES = (None, "", "FIRST FLOOR PLAN", "FOURTH FLOOR HVAC PLANS", "MECHANICAL 1ST FLOOR", "PROPOSED 4TH FLOOR",
          "2ND FLOOR PLANS", "3RD FLOOR DUCTWORK LAYOUT", "ROOF PLAN", "MECHANICAL SCHEDULES", "HVAC NOTES",
          "DOOR SCHEDULE", "ROOF SANITARY & STORM PLAN", "ELECTRICAL FLOOR PLAN", "3RD FLOOR FRAMING PLAN",
          "SPRINKLER FLOOR PLAN", "BUILDING PERMIT", "ZONING ANALYSIS", "SITE PLAN", "CELLAR", "WALL SECTIONS")
A_PLAN = {"sheet_number": "A-109.00", "sheet_title": "NINTH FLOOR PLAN", "page_number": 8}
M_PLAN = {"sheet_number": "M-109.00", "sheet_title": "NINTH FLOOR HVAC PLAN", "page_number": 9}


class TheCountsAreRefusedByTheReadingsOwnTest(unittest.TestCase):

    def reading_takes(self, page):
        """The reading's functions, asked one by one: in a set numbered either way."""
        for beside in ([], [A_PLAN, M_PLAN], [A_PLAN], [{"sheet_number": "A-1", "sheet_title": "1ST FLOOR PLAN"}]):
            got = plan_derive.pair_plan_sheets([page, *beside])
            took = ([p for pair in got["pairs"] for p in pair] + [r[0] for r in got["refused"]]
                    + got["unpaired_mech"] + (got.get("arch_only") or []) + (got.get("multi_level") or []))
            if any(p.get("page_number") == 1 for p in took):
                return True
        n = str(page["sheet_number"] or "")
        return (plan_derive.looks_like_a_mechanical_plan(page)
                or plan_sheet_roles.classify_sheet(page)["discipline"] in ("A", "M")
                or n.startswith(("A", "M-"))        # the schedules' sheets
                or self.opened_for_its_marks(page)
                or any(plan_only.is_family_plan(page, name) for name in plan_only.PLAN_ONLY))

    def opened_for_its_marks(self, page):
        """The door and window schedules are read off the sheet itself, whatever its number: that step, asked."""
        opened = []

        def open_page(p):
            opened.append(p)
            raise ValueError("only whether it is opened is asked")

        with patch.object(plan_openings, "log"):
            plan_openings.page_schedules([page], open_page)
        return bool(opened)

    def test_a_door_schedule_on_any_sheet_is_one_the_counts_stand_on(self):
        for n in (None, "ID-600", "S-101.00", "102", "A-400.00"):
            page = {"sheet_number": n, "sheet_title": "DOOR SCHEDULE", "page_number": 1, "file_hash": "h"}
            self.assertTrue(self.opened_for_its_marks(page), n)
            self.assertTrue(server._symbol_sheets([("filed", [page])]), n)
        self.assertFalse(self.opened_for_its_marks({"sheet_number": "S-101.00", "sheet_title": "COLUMN SCHEDULE"}))

    def test_they_never_part(self):
        apart = []
        for (n, t), d in itertools.product(itertools.product(NUMBERS, TITLES),
                                           (None, "mechanical", "architectural", "electrical")):
            page = {"sheet_number": n, "sheet_title": t, "discipline": d, "page_number": 1, "file_hash": "h"}
            seen = bool(server._symbol_sheets([("filed", [page])]))
            if seen != bool(self.reading_takes(page)):
                apart.append((n, t, d, "refuses" if seen else "missed"))
        self.assertEqual(apart, [])

    def test_a_sheet_that_carries_none(self):
        for n, t in ((None, "BUILDING PERMIT"), ("E-101.00", "ELECTRICAL FLOOR PLAN"), ("Z-001.00", "ZONING ANALYSIS"),
                     ("P-400.00", "PLUMBING DETAILS"), ("S-101.00", "3RD FLOOR FRAMING PLAN")):
            self.assertEqual(server._symbol_sheets([("filed", [{"sheet_number": n, "sheet_title": t}])]), set(), (n, t))

    def test_the_schedule_sheets_have_one_spelling(self):
        src = (BACKEND / "server.py").read_text(encoding="utf-8")
        self.assertNotIn('{"$regex": "^M-"}', src)
        self.assertNotIn('{"$regex": "^A"}', src)


class TheSheetsTheOtherStepsOpenAreKnownBefore(unittest.TestCase):

    def opened(self, page):
        """The steps themselves, over the sheet and possible partners of it."""
        floors = (("1ST", 1), ("2ND", 2), ("3RD", 3), ("4TH", 4))
        partners = ([{"sheet_number": f"A-10{k}.00", "sheet_title": f"{w} FLOOR PLAN"} for w, k in floors],
                    [{"sheet_number": f"P-20{k}.00", "sheet_title": f"{w} FLOOR PLUMBING PLAN"} for w, k in floors]
                    + [{"sheet_number": f"S-10{k}.00", "sheet_title": f"{w} FLOOR FRAMING PLAN"} for w, k in floors])
        seen = set()

        def open_page(p):
            seen.add(p["page_id"])
            return object()
        for beside in partners:
            pages = [dict(p, page_id=str(i), page_number=i) for i, p in enumerate([page, *beside])]
            tracks = [("filed", pages)]
            for step in (lambda: plan_openings.page_schedules(pages, open_page),
                         lambda: plan_plumbing_fixtures.run_plumbing(tracks, open_page),
                         lambda: plan_stacks.run_stacks(tracks, open_page, reader=lambda _png: []),
                         lambda: plan_structural.run_tracks(tracks, open_page),
                         lambda: plan_sleeves.read_sleeve_sheets(tracks, open_page, look=lambda _p: object()),
                         lambda: plan_sleeves.sheet_facts(tracks, open_page, ()),
                         lambda: plan_clash.opening_facts(tracks, open_page)):
                try:
                    step()
                except Exception:           # the page it opened is a stand-in
                    pass
        return "0" in seen

    def test_none_is_missed(self):
        missed, found = [], 0
        drawn = {"tags": [], "pipe_segments": [], "pipe_curves": []}
        fixtures = {"drawings": [{"marks": {"WC": 1}}], "orphans": {}, "spec": {}}
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        with patch.object(plan_stacks, "locate", lambda *a, **k: dict(drawn)), \
                patch.object(plan_plumbing_fixtures, "heater_schedule", lambda *_a: {"tags": {}, "rows": {}}), \
                patch.object(plan_plumbing_fixtures, "read_plan", lambda *_a: dict(fixtures)):
            for n, t in itertools.product((*NUMBERS, "P-501.00", "S-301.00", "A-101"),
                                          (*TITLES, "RISER DIAGRAM", "SHEAR WALL SCHEDULE", "1ST FLOOR PLUMBING PLAN",
                                           "FOURTH FLOOR", "ENLARGED PLANS", "4TH FLOOR SLEEVES", "STEEL DETAILS",
                                           "5TH-7TH FLOOR PLAN", "ROOF AND BULKHEAD PLAN")):
                page = {"sheet_number": n, "sheet_title": t}
                if self.opened(page):
                    found += 1
                    if not plan_derive.a_step_opens(page):
                        missed.append((n, t))
        self.assertEqual(missed, [])
        self.assertGreater(found, 50)

    def test_a_sheet_none_opens(self):
        for n, t in ((None, "BUILDING PERMIT"), ("Z-001.00", "ZONING ANALYSIS"), ("A-601.00", "WALL SECTIONS"),
                     ("E-101.00", "ELECTRICAL FLOOR PLAN"), (None, None)):
            self.assertFalse(plan_derive.a_step_opens({"sheet_number": n, "sheet_title": t}), (n, t))

    def test_every_structural_sheet_is_opened(self):
        """Any of them may print the column schedule, whatever its title says (lib.plan_columns_by_mark)."""
        self.assertTrue(plan_derive.a_step_opens({"sheet_number": "S-501.00", "sheet_title": "BRACED FRAME ISOMETRIC"}))


class EveryEndOfARunIsKnown(unittest.TestCase):

    def test_the_server_stores_no_other(self):
        """Every finish(...) of the server names an end of the one list."""
        tree = ast.parse((BACKEND / "server.py").read_text(encoding="utf-8"))
        named = set()
        for call in ast.walk(tree):
            if (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and call.func.attr == "finish"
                    and getattr(call.func.value, "id", "") == "tracker"):
                for node in ast.walk(call.args[0]):
                    if isinstance(node, ast.Constant) and isinstance(node.value, str):
                        self.assertEqual(node.value, "newer", "an end spelled by hand")
                    if isinstance(node, ast.Name) and node.id.isupper():
                        named.add(getattr(plan_pass_progress, node.id))
        self.assertEqual(named, set(plan_pass_progress.ENDS))

    def test_a_refused_reading_says_why(self):
        async def refused(pid, actor=None, progress=None):
            return {"written": 0, "refused": "AR.pdf could not be read. Add it again."}

        async def body(w):
            await Q.first(w)
            pid = w.cos["co-a"][0]
            with patch.object(server, "_plan_glyph_pass", refused):
                await T.tap(w)
                await T.run_ends(w, pid)
            last = (await H.Client().request(
                "co-a@t.test", "GET", f"/api/projects/{pid}/plan-glyphs/status")).json()["last_result"]
            self.assertEqual(last["result"], "failed")
            self.assertEqual(last["summary"], {"reason": "AR.pdf could not be read. Add it again.", "refused": True})
        T.play(body)


class AKeptCopyIsNamedOnlyWhenItIsProven(unittest.TestCase):

    V1, V2, V3 = F.pdf(1), F.pdf(2), F.pdf(3)

    def after_a_third(self, *, stored, page, row=None, third=None, blind=False):
        """The file row after a new version arrived over a row whose object
        holds `stored` and whose page in use says `page`."""
        h = F.Harness()
        h.dropbox = {"/Job/AR.pdf": self.V1}
        with F.keyed():
            F.sync(h)
            rec = h.db.project_files.docs[0]
            for k in ("read_r2_key", "read_hash", "read_at", "read_version_at"):
                rec.pop(k, None)
            h.db["document_page_index"].docs.append(dict(
                {"_id": "p1", "project_id": h.pid, "file_id": str(rec["_id"]), "page_number": 1,
                 "sheet_number": "A-101.00", "sheet_title": "FIRST FLOOR PLAN",
                 "index_version": 3, "page_complete": True}, **page))
            h.store.objects[rec["r2_key"]] = stored
            rec.update(row or {})
            h.dropbox = {"/Job/AR.pdf": third or self.V3}

            def nope(*a, **k):
                raise RuntimeError("bucket down")
            if blind:
                with patch.object(h.store, "get_object", nope):
                    F.sync(h)
            else:
                F.sync(h)
        self.h = h
        return h.db.project_files.docs[0]

    def refusal(self):
        with self.h.patched():
            return asyncio.run(server._unkept_copy_refusal(self.h.pid))

    def test_the_copy_is_another_version(self):
        rec = self.after_a_third(stored=self.V2, page={"file_hash": Q.md5(self.V1)})
        self.assertFalse(drawing_files.old_copy_kept(rec), rec.get("read_r2_key"))
        self.assertIsNone(rec.get("read_hash"))
        self.assertIn("kept no copy", self.refusal() or "")

    def test_the_copy_is_the_pages_own(self):
        rec = self.after_a_third(stored=self.V1, page={"file_hash": Q.md5(self.V1)})
        self.assertTrue(drawing_files.old_copy_kept(rec))
        self.assertEqual(rec["read_hash"], Q.md5(self.V1))
        self.assertIsNone(self.refusal())

    def test_a_third_version_that_cannot_be_opened(self):
        """No job reads it, so nothing else would hold a reading."""
        self.after_a_third(stored=self.V2, page={"file_hash": Q.md5(self.V1)}, third=b"not a pdf")
        self.assertIn("kept no copy", self.refusal() or "")

    def test_by_the_times_when_the_pages_do_not_say(self):
        t = now() - timedelta(days=3)
        for came, written, kept in ((t, t + timedelta(hours=1), True), (t, t - timedelta(hours=1), False),
                                    (t, None, False), (None, t, False)):
            for blind in (False, True):
                rec = self.after_a_third(
                    stored=self.V2, blind=blind, page={"file_hash": "x" if blind else None, "indexed_at": written},
                    row={"content_changed_at": came, **({} if came else {"updated_at": None, "created_at": None})})
                self.assertEqual(drawing_files.old_copy_kept(rec), kept, (came, written, blind))

    def test_a_stale_name_is_taken_back(self):
        rec = self.after_a_third(stored=self.V2, page={"file_hash": Q.md5(self.V1)},
                                 row={"read_r2_key": "older", "read_hash": "older"})
        self.assertFalse(drawing_files.old_copy_kept(rec))


if __name__ == "__main__":
    unittest.main()
