"""A tag outline with no readable tag: found by the pass on any sheet, asked about, never confirmed until answered.
Synthetic drawings and records only (the repo is public)."""
import asyncio
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import HTTPException

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import test_a_person_confirms_what_the_drawing_read_cannot_settle as T  # noqa: E402
import test_review_1139b_tag_outlines as O  # noqa: E402
import server  # noqa: E402
from lib import plan_openings as op  # noqa: E402
from lib import plan_sheet_check as sc  # noqa: E402
from lib import plan_spot_questions as psq  # noqa: E402

SHEET, TITLE, PNO = T.FLOORS[1]
MARKS = {t: T.FAMILY for t in T.TAGS}


def _item(places=((400.0, 300.0, False),), unlearned=(), reads=()):
    return sc.health_item(SHEET, "filed", TITLE, [{"x": x, "y": y, "families": [T.FAMILY], "plain": plain}
                                                  for x, y, plain in places],
                          [{"x": x, "y": y, "mark": m, "noun": "door"} for x, y, m in reads], MARKS, unlearned, {}, ())


class World:
    def __init__(self, item):
        self.db, self.page_ids = T._evidence(health=[item])
        self.page = T._page(1)
        doc = sc.build(T.PID, item, self.page, None, now=T.NOW, company_id=T.CID)
        self.db[sc.COLLECTION].docs.append(doc)

    def run(self, coro_fn):
        async def current(_pid):
            return [], {("filed", SHEET): self.page}, {}

        async def noop(*a, **k):
            return None

        async def now_pages(_pid):
            return [("filed", [self.page])], {}

        with patch.object(server, "db", self.db), patch.object(server, "_glyph_page_ids", self.page_ids), \
                patch.object(server, "_spot_current_items", current), patch.object(server, "audit_log", noop), \
                patch.object(server, "_spot_blockers", T._no_blockers), patch.object(server, "_glyph_pages", now_pages):
            return asyncio.run(coro_fn())

    def doc(self):
        return self.db[sc.COLLECTION].docs[0]

    def lines(self):
        records = self.run(lambda: server._glyph_evidence(T.PID, "", everything=True))
        return [ln for ln in T._dw(T.TX.build(records, [], {}).lines) if ln.scope == "Floor" and "1ST" in ln.level]

    def questions(self):
        return self.run(lambda: server.list_spot_questions(T.PID, current_user=T.MARIA))["questions"]

    def answer(self, q, verdict, mark=None, seen=None, shown=None):
        body = server.SpotAnswer(verdict=verdict, mark=mark, shown=shown or q["shown"], seen=seen or q["seen"])
        return self.run(lambda: server.answer_spot_question(T.PID, q["group_id"], q["spot_id"], body,
                                                            current_user=T.MARIA))


def _outline_q(w):
    return next(q for q in w.questions() if q["question"] == "Is this a door or window tag?")


def test_an_unanswered_outline_leaves_the_floor_a_minimum_and_says_why():
    w = World(_item())
    lines = w.lines()
    assert lines and all(ln.minimum and "hold" in ln.check and "not confirmed" in ln.check for ln in lines), lines


def test_the_question_offers_the_schedules_marks_and_a_named_mark_is_counted():
    w = World(_item())
    before = {ln.tag: ln.qty for ln in w.lines()}
    q = _outline_q(w)
    assert sorted(q["marks"]) == sorted(T.TAGS) and q["verdicts"] == {"yes": "tag", "no": "not_a_tag", "not_sure": "not_sure"}
    mark = next(t for t in T.TAGS if any(k.replace("Type ", "") == t for k in before))
    w.answer(q, "tag", mark)
    after = w.lines()
    name = next(k for k in before if k.replace("Type ", "") == mark)
    assert {ln.tag: ln.qty for ln in after}[name] == before[name] + 1, (before, after)
    assert not any("tag outline" in ln.check for ln in after)


def test_not_a_tag_clears_the_floor_and_counts_nothing():
    w = World(_item())
    before = {ln.tag: ln.qty for ln in w.lines()}
    w.answer(_outline_q(w), "not_a_tag")
    after = w.lines()
    assert {ln.tag: ln.qty for ln in after} == before and not any(ln.minimum or "tag outline" in ln.check for ln in after)


def test_not_sure_keeps_the_floor_unconfirmed():
    w = World(_item())
    w.answer(_outline_q(w), "not_sure")
    assert all(ln.minimum for ln in w.lines())


@pytest.mark.parametrize("kw,code", [
    (dict(verdict="tag", mark=None), 422), (dict(verdict="tag", mark="Z9"), 422), (dict(verdict="all_marked"), 422),
    (dict(verdict="tag", mark="D36", seen="x"), 409), (dict(verdict="tag", mark="D36", shown="x"), 409),
])
def test_a_wrong_or_stale_answer_writes_nothing(kw, code):
    w = World(_item())
    q = _outline_q(w)
    with pytest.raises(HTTPException) as e:
        w.answer(q, **kw)
    assert e.value.status_code == code and w.doc()["places"][0].get("answer") is None


def test_plain_rectangles_are_asked_about_together():
    w = World(_item(places=((400.0, 300.0, True), (500.0, 300.0, True), (600.0, 300.0, True))))
    q = next(q for q in w.questions() if q["kind"] == "spot_group")
    assert q["question"] == "Are any of these 3 places door or window tags?" and len(q["members"]) == 3
    assert q["verdicts"]["yes"] == "not_a_tag" and len(q["singles"]) == 3
    body = server.SpotAnswerMany(shown=q["shown"], members=[{"group_id": m["group_id"], "spot_id": m["spot_id"],
                                                             "seen": m["seen"], "verdict": "not_a_tag"}
                                                            for m in q["members"]])
    w.run(lambda: server.answer_spot_questions_many(T.PID, body, current_user=T.MARIA))
    assert [p["answer"] for p in w.doc()["places"]] == ["no"] * 3 and not any(ln.minimum for ln in w.lines())


def test_a_floor_with_no_learnable_shape_is_asked_about_and_unconfirmed_until_yes():
    w = World(_item(places=(), unlearned=(T.FAMILY,), reads=((100.0, 100.0, "D36"),)))
    q = next(q for q in w.questions() if q["group_id"] == w.doc()["_id"])
    assert q["question"] == "Are all the door and window tags on this floor circled?" and q["tap"] is True
    w.answer(q, "all_marked")
    assert not [q for q in w.questions() if q["group_id"] == w.doc()["_id"] and q["answer"] is None]


def test_a_tapped_place_becomes_a_doubtful_place_once():
    w = World(_item(places=()))
    cid = w.doc()["_id"]

    class Pg:
        width, height = 1000, 800

        def close(self):
            pass

    async def pdf(*a, **k):
        return "x"

    body = server.SpotMissing(group_id=cid, taps=[{"x": 0.5, "y": 0.5}, {"x": 0.501, "y": 0.5}])
    with patch("lib.plan_page.open_page", lambda *a, **k: Pg()), patch.object(server, "_spot_pdf", pdf):
        out = w.run(lambda: server.tap_missing_tags(T.PID, body, current_user=T.MARIA))
    assert out == {"added": 1} and [p["tapped"] for p in w.doc()["places"]] == [True]
    assert _outline_q(w)["marks"] and w.lines() and all(ln.minimum for ln in w.lines())


# ── the pass ───────────────────────────────────────────────────────────────

FAMS = {"DOOR SCHEDULE": {"tags": ["D3", "D4"], "kind": "door"}, "WINDOW SCHEDULE": {"tags": ["W1"], "kind": "window"}}


def _sheet(n=4, extra=()):
    ws, dr, reads = [], [], []
    for i in range(n):
        cx = 100 + 60 * i
        ws.append(O.mark_word("D3", cx, 100))
        dr.append(O.outline("pill", cx, 100))
        reads.append({"x": cx, "y": 100})
    return O.page(ws, dr + list(extra)), {"census": {"D3": {"read_at": reads}}, "legend": []}


def test_every_sheet_is_checked_with_the_shapes_of_the_whole_set():
    clean, got = _sheet()
    lone, got2 = _sheet(n=1, extra=[O.outline("pill", 400, 300)])       # one tag: the shape is learned from the other sheet
    bare, got3 = O.page([], [O.outline("pill", 400, 300)]), {"census": {}, "legend": []}
    items = op.sheet_checks([("A1", "1", clean, got), ("A2", "2", lone, got2), ("A3", "3", bare, got3)], FAMS, "filed")
    assert [len(i["places"]) for i in items] == [0, 1, 1]
    assert [i["unlearned"] for i in items] == [[], [], []]
    assert items[0]["reconciled_families"] == ["DOOR SCHEDULE"] and len(items[0]["reads"]) == 4


def test_two_tags_in_a_set_leave_the_floor_to_be_looked_at():
    pg, got = _sheet(n=2)
    item = op.sheet_checks([("A1", "1", pg, got)], FAMS, "filed")[0]
    assert item["places"] == [] and item["unlearned"] == ["DOOR SCHEDULE"] and item["reconciled_families"] == []


# ── a tag that was read is never thrown away because other places print the same letters ──

def test_a_mark_with_unsettled_places_keeps_its_read_tags_held_and_states_no_row():
    got = {"records": {"DOOR SCHEDULE": [{"tag": "D1", "held": True}, {"tag": "B"}]}}
    assert [r["tag"] for r in op._stated(got)["records"]["DOOR SCHEDULE"]] == ["B"]


def test_the_takeoff_says_at_least_the_tags_read_on_a_floor_that_is_waiting():
    db, page_ids = T._evidence()
    health = next(h for h in db.plan_set_health.docs if h["subject"] == "D36")
    health["counted"] = 3
    with patch.object(server, "db", db), patch.object(server, "_glyph_page_ids", page_ids):
        records = asyncio.run(server._glyph_evidence(T.PID, "", everything=True))
    t = T.TX.build(records, [], {})
    mine = [ln for ln in T._dw(t.lines) if ln.tag.replace("Type ", "") == "D36" and ln.minimum and ln.qty == 3]
    assert mine and "other places" in mine[0].check, T._dw(t.lines)
    assert not any(ln.tag.replace("Type ", "") == "D36" and ln.scope == "Building" for ln in T._dw(t.lines))
