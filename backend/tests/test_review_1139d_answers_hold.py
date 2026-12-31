"""AN ANSWER HOLDS FOR EXACTLY WHAT IT WAS GIVEN ON (review 2026-12-23): through the real routes and the real takeoff, over
stored records. A file swapped and put back, a release, a restart, two people at once, a tap beside a tag, a later reading of
the same place: the answer is kept when nothing changed, asked again when something did, and never counts one tag twice.
Made-up records only (the repo is public)."""
import asyncio
import sys
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import HTTPException

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import server  # noqa: E402
from drawn_plan_world import held_open  # noqa: E402
import test_a_person_confirms_what_the_drawing_read_cannot_settle as T  # noqa: E402
from lib import plan_sheet_check as sc  # noqa: E402
from lib import plan_spot_questions as Q  # noqa: E402

JOE = dict(T.MARIA, id="u-joe", full_name="Joe Park")
SHEET = (2592.0, 1728.0)


class Page:
    width, height = SHEET

    def close(self):
        pass


class World:
    """T's three floors, whose D36 refusals, readings and files a test can change between two calls. Floor 2 holds a row for
    each of the 9 D36 tags the pass read, as the present pass stores them."""

    def __init__(self, refusals=(), extra=(), read=9):
        self.ref, self.extra, self.live = dict(refusals), list(extra), {}
        self.db, self._ids = T._evidence(groups=[])
        self.hash, self.file_id = {lv: T.FILE_HASH for lv in T.FLOORS}, "f-ar"
        self.rows(read)

    def rows(self, n, at=None):
        page = T.OIDS[2]
        kept = [r for r in self.db.plan_records.docs if str(r.get("page_id")) != page]
        for i, r in enumerate(T._rows(2, {"D36": n, "F1": 16})):
            r["ordinal"] = 7000 + i
            if r.get("label") == "D36":
                x, y = at if at and i == n - 1 else (100.0 + 40 * i, 70.0)
                r["payload"].update(label_at=[x, y], symbol_at=[x, y], symbol_bbox=[x - 10, y - 10, x + 10, y + 10])
            kept.append(dict(r, project_id=T.PID))
        self.db.plan_records.docs[:] = kept

    def pages(self):
        return {("filed", T.FLOORS[lv][0]): dict(T._page(lv, hash_=self.hash[lv]), file_id=self.file_id) for lv in T.FLOORS}

    def run(self, coro_fn):
        w = self
        self.db.plan_set_health.docs[:] = (
            [dict(T._health(lv, t, r, p), counted=r, project_id=T.PID) for (lv, t), (r, p) in self.ref.items()]
            + [dict(h, project_id=T.PID) for h in self.extra]
            + [{"kind": "marker", "sheet": "A-101.00", "subject": "x", "project_id": T.PID, "detail": "read"}])
        for d in self.db.document_page_index.docs:
            for lv, o in T.OIDS.items():
                if str(d["_id"]) == o:
                    d.update(file_hash=self.hash[lv], file_id=self.file_id)
        # the job's files as they are now: a page whose file is gone is a deleted drawing (server._pages_lost)
        self.db.project_files.docs[:] = [{"_id": f, "project_id": T.PID, "company_id": T.CID, "name": "AR.pdf", "is_deleted": False}
                                         for f in sorted({p["file_id"] for p in self.pages().values()})]

        async def glyph_pages(_p, **_how):
            return [("filed", list(w.pages().values()))], {}

        async def items(_p):
            return Q.refusal_items([dict(h) for h in w.db.plan_set_health.docs]), w.pages(), {w.file_id: {"r2_key": "k"}}

        async def none(*a, **k):
            return None

        async def empty(*a, **k):
            return {}

        async def schedules(*a, **k):
            return [{"name": T.FAMILY, "columns": [], "rows": [], "tier": "text_layer", "sheet_number": "A-402.00",
                     "form": "panels_text", "marks": T.TAGS, "qty": {}, "shapes": {}}]

        async def company(_p):
            return T.CID

        async def pdf(files, file_id, _h):
            if str(file_id) not in files:
                raise FileNotFoundError("the drawing file is not available")
            return "x.pdf"

        def read(_path, pno, tags, *a, **k):
            lv = next(v for v, f in T.FLOORS.items() if f[2] == pno)
            return {t: w.live.get((lv, t)) or T._live(lv, t, *w.ref[(lv, t)]) for t in tags}
        st = ExitStack()
        for n, v in dict(db=self.db, _glyph_pages=glyph_pages, _spot_current_items=items, audit_log=none, _spot_blockers=empty,
                         _opening_schedules_for_questions=schedules, _project_company_id=company, _spot_pdf=pdf,
                         _spot_read_page=read, _glyph_page_ids=self._ids).items():
            st.enter_context(patch.object(server, n, v))
        st.enter_context(patch("lib.plan_page.open_page", lambda *a, **k: Page()))
        with st:
            return asyncio.run(coro_fn())

    def prepare(self):
        self.run(lambda: server._spot_prepare(T.PID))
        return self

    def listed(self):
        return self.run(lambda: server.list_spot_questions(T.PID, current_user=T.MARIA))

    def open(self):
        return [q for q in self.listed()["questions"] if q.get("answer") not in ("yes", "no")]

    def floor(self):
        return next(q for q in self.listed()["questions"] if q["kind"] == "complete")

    def say(self, q, button, user=T.MARIA, mark=None):
        if q.get("members"):
            b = server.SpotAnswerMany(shown=q["shown"], members=[
                {"group_id": m["group_id"], "spot_id": m["spot_id"], "seen": m["seen"], "verdict": q["verdicts"][button]} for m in q["members"]])
            return self.run(lambda: server.answer_spot_questions_many(T.PID, b, current_user=user))
        b = server.SpotAnswer(verdict=q["verdicts"][button], shown=q["shown"], seen=q["seen"], mark=mark)
        return self.run(lambda: server.answer_spot_question(T.PID, q["group_id"], q["spot_id"], b, current_user=user))

    def settle(self, mark="D36"):
        """yes to every question"""
        for _ in range(8):
            qs = self.open()
            if not qs:
                return self
            self.say(qs[0], "yes", mark=mark if qs[0].get("marks") else None)
        raise AssertionError("the questions never end")

    def tap(self, x, y, user=T.MARIA, q=None):
        q = q or self.floor()
        b = server.SpotMissing(group_id=q["group_id"], seen=q["seen"], taps=[{"x": x / SHEET[0], "y": y / SHEET[1]}])
        return self.run(lambda: server.tap_missing_tags(T.PID, b, current_user=user))

    def count(self, tag="D36", scope="Floor", level="2ND"):
        with_ = self.run(lambda: server._glyph_evidence(T.PID, "", everything=True))
        t = T.TX.build(with_, [], {})
        a = T._line(t.lines, tag, scope, level)
        return (a.qty, "at least" if held_open(a) else "exact") if a else None        # (the building's other floors nobody was asked about)

    def groups(self):
        return self.db[Q.COLLECTION].docs


def item(places=(), more=(), marks=None):
    """floor 2's own check: F1 tags read, no tag shape learned, so the floor is looked at"""
    reads = [{"x": x, "y": y, "mark": "F1", "noun": "door"} for x, y in ((100.0, 100.0), (2000.0, 1400.0))]
    return sc.health_item(T.FLOORS[2][0], "filed", T.FLOORS[2][1], list(places), reads + list(more),
                          marks or {t: T.FAMILY for t in T.TAGS}, (T.FAMILY,), {}, ())


SPOT = {"x": 800.0, "y": 700.0, "families": [T.FAMILY], "words": [], "plain": False}


# ── three places, three answers, three tags ──────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("n", [1, 2, 3, 5, 9])
def test_different_places_on_one_floor_all_count_within_three_questions(n):
    w = World({(2, "D36"): (9, 9 + n)}).prepare()
    assert w.count() == (9, "at least")
    asked = w.open()
    assert len(asked) <= sc.MAX_QUESTIONS and sum(len(q.get("members") or [1]) for q in asked if q["kind"] != "complete") == n
    w.settle()
    assert w.count() == (9 + n, "exact") and w.count("D36", "Building", "") == (10 + n, "exact")
    assert not w.listed()["summary"]["not_asked"]


def test_a_yes_counts_when_it_is_given():
    """the places are counted at once; the floor stays "at least" until its last look"""
    w = World({(2, "D36"): (9, 11)}).prepare()
    w.say(w.open()[0], "yes")
    assert w.count() == (10, "at least")
    w.say(next(q for q in w.open() if q["kind"] != "complete"), "yes")
    assert w.count() == (11, "at least")
    w.settle()
    assert w.count() == (11, "exact")


# ── a file swapped and put back, a release, the same file again ──────────────────────────────────────────────────────────
def test_a_wrong_file_in_and_the_right_one_back_keeps_every_answer():
    w = World({(2, "D36"): (9, 12)}).prepare().settle()
    assert w.count() == (12, "exact")
    w.hash[2] = "another-file"
    w.prepare()
    assert w.count() != (12, "exact") and w.open()
    w.hash[2] = T.FILE_HASH
    w.prepare()
    assert w.count() == (12, "exact") and not w.open()


def test_the_same_reading_again_asks_nothing_again():
    w = World({(2, "D36"): (9, 11)}).prepare().settle()
    for g in w.groups():                                        # stored by the release before this one
        g.pop("reader_version", None)
    assert w.count() == (11, "exact"), "a release alone took a confirmed floor back"
    w.prepare()
    assert w.count() == (11, "exact") and not w.open()


def test_a_reading_that_found_something_else_takes_the_floors_look_again():
    w = World({(2, "D36"): (9, 11)}).prepare().settle()
    for g in w.groups():
        g.pop("reader_version", None)
    w.ref = {(2, "D36"): (9, 12)}
    assert w.count()[1] == "at least"
    w.prepare()
    assert w.count()[1] == "at least"
    # three questions were asked already: the new place is named with its reason, and the floor look - which cannot be confirmed
    # while that place is open - is not asked as a question whose every Yes is refused
    assert not w.open() and [x["tag"] for x in w.listed()["summary"]["not_asked"]] == ["D36"]


def test_the_same_file_uploaded_again_keeps_its_pictures():
    w = World({(2, "D36"): (9, 11)}).prepare()
    q = w.open()[0]
    q = (q.get("members") or [q])[0]
    w.file_id = "f-again"
    png = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c6364f8cf500f0003860180"
                        "5a347d6b0000000049454e44ae426082")
    with patch("lib.plan_spot_questions.render_crop", lambda *a, **k: png):
        assert w.run(lambda: server.spot_question_crop(T.PID, q["group_id"], q["spot_id"], current_user=T.MARIA))["width"] == 1


# ── while the drawings are being prepared ────────────────────────────────────────────────────────────────────────────────
def _pending(w, updated_at):
    p = w.pages()[("filed", "A-102.00")]
    w.groups().append({"_id": Q.group_id(T.PID, "filed", "A-102.00", "D36", Q.page_hash(p["file_hash"], p["page_number"])),
                       "project_id": T.PID, "status": Q.PENDING, "track": "filed", "sheet_number": "A-102.00", "tag": "D36",
                       "file_id": "f-ar", "page_number": 15, "file_hash": T.FILE_HASH, "updated_at": updated_at, "spots": [],
                       "read_symbols": [], "page_hash": Q.page_hash(p["file_hash"], p["page_number"])})


@pytest.mark.parametrize("minutes", [0, 30])
@pytest.mark.parametrize("ends,state", [("done", "ready"), ("failed", "needs_prepare")])
def test_a_server_that_stopped_while_preparing_is_not_preparing_for_ever(minutes, ends, state):
    """what a stopped server left behind is started again by itself, once (lib.run_queue); if that run fails, a button is there"""
    w = World({(2, "D36"): (9, 11)})
    _pending(w, datetime.now(timezone.utc) - timedelta(minutes=minutes))
    assert w.listed()["state"] == "preparing"
    job, = [d for d in w.db[server.run_queue.QUEUE].docs if d["kind"] == "questions"]
    assert job["auto"] and job["status"] in server.run_queue.ACTIVE
    server._SPOT_RUNNING.discard(T.PID)
    if ends == "done":
        w.prepare()
    job.update(status=ends)
    out = w.listed()
    assert out["state"] == state and bool(out["problem"]) == (ends == "failed")


def test_a_screen_left_open_while_preparing_changes_nothing_about_what_is_asked():
    """the three questions are chosen from all of them, not from the first ones to be ready"""
    look = list(range(100, 160))

    def world():
        w = World({(2, "D36"): (9, 12), (3, "G2"): (0, 4), (4, "G2"): (0, 4)})
        for lv in (3, 4):
            live = T._live(lv, "G2", 0, 4)
            live["looks"] = [(x, y, look) for x, y in live["unseated"]]
            w.live[(lv, "G2")] = live
        return w
    asked = lambda w: sorted((q["kind"], q["question"], q.get("floor") or "") for q in w.listed()["questions"])
    quiet, watched, states = world().prepare(), world(), []
    coll = watched.db[Q.COLLECTION]
    write = coll.update_one

    async def and_look(*a, **k):
        r = await write(*a, **k)
        states.append((await server.list_spot_questions(T.PID, current_user=T.MARIA))["state"])
        return r
    coll.update_one = and_look
    server._SPOT_RUNNING.add(T.PID)
    try:
        watched.prepare()
    finally:
        server._SPOT_RUNNING.discard(T.PID)
        coll.update_one = write
    assert states and set(states) == {"preparing"}
    assert asked(quiet) == asked(watched) and len(asked(quiet)) == 2          # the floor look is the third, when these are answered


# ── a tag with no circle, tapped ─────────────────────────────────────────────────────────────────────────────────────────
def test_two_people_who_tap_one_tag_add_one():
    w = World(extra=[item()]).prepare()
    q = w.floor()
    assert w.tap(803, 705, q=q) == {"added": 1, "reopened": 0, "already": 0}
    assert w.tap(792, 696, user=JOE, q=q) == {"added": 0, "reopened": 0, "already": 1}
    w.settle()
    assert w.count() == (10, "exact")


def test_a_tap_on_a_tag_that_is_counted_adds_nothing_and_says_so():
    w = World(extra=[item()]).prepare()
    assert w.tap(2003, 1395) == {"added": 0, "reopened": 0, "already": 1}


def test_a_tap_where_somebody_said_not_a_tag_asks_that_place_again():
    w = World(extra=[item()]).prepare()
    w.tap(800, 700)
    w.say(next(q for q in w.open() if q["kind"] != "complete"), "no")
    assert w.count() == (9, "at least")                      # the floor itself is still to be looked at
    assert w.tap(801, 701, user=JOE) == {"added": 0, "reopened": 1, "already": 0}
    assert [q["kind"] for q in w.open()].count("complete") == len(w.open()) - 1
    w.settle()
    assert w.count() == (10, "exact")


@pytest.mark.parametrize("off", [0, 6, 12, 15, 18])
def test_a_tag_a_person_tapped_and_a_later_reading_finds_is_one_tag(off):
    w = World(extra=[item()]).prepare()
    w.tap(800 + off, 700)
    w.settle()
    assert w.count() == (10, "exact")
    w.extra = [item(more=[{"x": 800.0, "y": 700.0, "mark": "D36", "noun": "door"}])]
    w.rows(10, at=(800.0, 700.0))
    assert w.count()[0] == 10, "the tag is counted twice"
    w.prepare()
    assert w.count()[0] == 10
    w.settle()
    assert w.count() == (10, "exact")


def test_two_tags_side_by_side_that_a_person_tapped_are_two():
    w = World(extra=[item()]).prepare()
    q = w.floor()
    w.tap(800, 700, q=q)
    w.tap(840, 700, q=q)
    w.settle()
    assert w.count() == (11, "exact")


# ── a person's "Not a tag" ───────────────────────────────────────────────────────────────────────────────────────────────
def test_not_a_tag_is_listed_with_who_said_it_and_can_be_taken_back():
    w = World(extra=[item([SPOT])]).prepare()
    w.say(next(q for q in w.open() if q["kind"] != "complete"), "no")
    row, = w.listed()["not_counted"]
    assert row["person"] is True and "Maria Lopez" in row["why"] and "Not a tag" in row["why"]
    b = server.SpotAnswer(verdict="not_sure", shown=row["shown"], seen=row["seen"])
    w.run(lambda: server.answer_spot_question(T.PID, row["group_id"], row["spot_id"], b, current_user=JOE))
    assert not w.listed()["not_counted"] and [q for q in w.open() if q["kind"] != "complete"]


@pytest.mark.parametrize("button,after", [("yes", 10), ("no", 9)])
def test_not_a_tag_never_silently_removes_a_tag_that_a_later_reading_reads(button, after):
    w = World(extra=[item([SPOT])]).prepare()
    w.say(next(q for q in w.open() if q["kind"] != "complete"), "no")
    w.extra = [item(more=[{"x": 800.0, "y": 700.0, "mark": "D36", "noun": "door"}])]
    w.rows(10, at=(800.0, 700.0))
    for _ in range(2):                                         # before anybody opens the questions, and after
        assert w.count() == (10, "at least"), "a read tag always counts"
        w.prepare()
    q, = [q for q in w.open() if q["kind"] != "complete"]
    w.say(q, button, mark="D36" if button == "yes" else None)
    w.settle()
    assert w.count() == (after, "exact")
    assert len(w.listed()["not_counted"]) == (0 if button == "yes" else 1)


# ── the floor picture an answer was given on ─────────────────────────────────────────────────────────────────────────────
def test_a_floor_yes_is_about_the_circles_that_were_shown():
    w = World({(2, "D36"): (9, 11)}).prepare()
    for _ in range(2):
        w.say(next(q for q in w.open() if q["kind"] != "complete"), "yes")
    on_joes_screen = w.floor()
    w.say(next(q for q in w.listed()["questions"] if q["kind"] == "spot"), "no")
    with pytest.raises(HTTPException) as e:
        w.say(on_joes_screen, "yes", user=JOE)
    assert e.value.status_code == 409 and w.count()[1] == "at least"


def test_a_tag_read_since_the_picture_was_shown_is_not_covered_by_the_answer():
    w = World(extra=[item()]).prepare()
    q = w.floor()
    check, = w.db[sc.COLLECTION].docs
    check["reads"].append({"x": 1200.0, "y": 900.0, "mark": "F1", "noun": "door"})
    for act in (lambda: w.say(q, "yes"), lambda: w.tap(800, 700, q=q)):
        with pytest.raises(HTTPException) as e:
            act()
        assert e.value.status_code == 409
    w.say(w.floor(), "yes")
    assert not w.open()


# ── nothing is asked twice, and never more than three ────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("places", [2, 4, 7])
def test_a_set_with_more_doubts_than_questions_asks_them_together(places):
    spots = [dict(SPOT, x=200.0 + 300 * i, y=700.0) for i in range(places)]
    w = World({(2, "D36"): (9, 11)}, extra=[item(spots)]).prepare()
    new = w.open()
    assert len(new) <= sc.MAX_QUESTIONS and not w.listed()["summary"]["not_asked"]
    ids = [(m["group_id"], m["spot_id"]) for q in new for m in (q.get("members") or [q])]
    assert len(ids) == len(set(ids))
