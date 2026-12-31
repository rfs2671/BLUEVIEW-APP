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
import spot_post  # noqa: E402
from drawn_plan_world import held_open  # noqa: E402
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

        async def now_pages(_pid, **_how):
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
    assert lines and all(ln.minimum and "waiting for an answer" in ln.check and "at least" in ln.sentence for ln in lines), lines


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
    assert after and not any(held_open(ln) for ln in after)


def test_not_a_tag_clears_the_floor_and_counts_nothing():
    w = World(_item())
    before = {ln.tag: ln.qty for ln in w.lines()}
    w.answer(_outline_q(w), "not_a_tag")
    after = w.lines()
    assert {ln.tag: ln.qty for ln in after} == before and not any(held_open(ln) for ln in after)


def test_not_sure_keeps_the_floor_unconfirmed():
    w = World(_item())
    w.answer(_outline_q(w), "not_sure")
    assert w.lines() and all(held_open(ln) for ln in w.lines())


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
    assert [p["answer"] for p in w.doc()["places"]] == ["no"] * 3 and w.lines() and not any(held_open(ln) for ln in w.lines())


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

    body = server.SpotMissing(group_id=cid, taps=[{"x": 0.5, "y": 0.5}, {"x": 0.501, "y": 0.5}],
                              seen=spot_post.circled(w.db, cid, "complete", ""))
    with patch("lib.plan_page.open_page", lambda *a, **k: Pg()), patch.object(server, "_spot_pdf", pdf):
        out = w.run(lambda: server.tap_missing_tags(T.PID, body, current_user=T.MARIA))
    assert out == {"added": 1, "reopened": 0, "already": 1} and [p["tapped"] for p in w.doc()["places"]] == [True]
    assert _outline_q(w)["marks"] and w.lines() and all(held_open(ln) for ln in w.lines())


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
    items, _excused = op.sheet_checks([("A1", "1", clean, got), ("A2", "2", lone, got2), ("A3", "3", bare, got3)], FAMS, "filed")
    assert [len(i["places"]) for i in items] == [0, 1, 1]
    assert [i["unlearned"] for i in items] == [[], [], []]
    assert items[0]["reconciled_families"] == ["DOOR SCHEDULE"] and len(items[0]["reads"]) == 4


def test_two_tags_in_a_set_leave_the_floor_to_be_looked_at():
    pg, got = _sheet(n=2)
    item = op.sheet_checks([("A1", "1", pg, got)], FAMS, "filed")[0][0]
    assert item["places"] == [] and item["unlearned"] == ["DOOR SCHEDULE"] and item["reconciled_families"] == []



# ── a tag that was read is counted and said, "at least", everywhere while a place is open ──

def _open_world(open_):
    """the evidence world with its rows counted by the pass as they are now: a refused mark keeps its rows"""
    db, page_ids = T._evidence()
    for h in db.plan_set_health.docs:
        h["counted"] = 1
    if not open_:
        db.plan_set_health.docs[:] = [h for h in db.plan_set_health.docs if h["kind"] != psq.KIND]
    with patch.object(server, "db", db), patch.object(server, "_glyph_page_ids", page_ids):
        return asyncio.run(server._glyph_evidence(T.PID, "", everything=True))


def test_no_door_line_disappears_and_an_open_one_says_at_least_in_takeoff_and_chat():
    from lib import plan_search as S
    shut, opened = _open_world(False), _open_world(True)
    a = {(ln.tag, ln.scope, ln.level): ln for ln in T._dw(T.TX.build(shut, [], {}).lines)}
    b = {(ln.tag, ln.scope, ln.level): ln for ln in T._dw(T.TX.build(opened, [], {}).lines)}
    assert a and set(a) <= set(b), sorted(set(a) - set(b))
    assert all(b[k].qty == a[k].qty for k in a)
    # the building total, and each floor whose sheet is waiting; on a floor with nothing open only the plan's word is missing a second
    waiting = {T.FLOORS[lv][1] for lv, tag, *_ in T.REFUSED if tag == "D36"}
    d36 = [ln for k, ln in b.items() if "D36" in k[0]]
    assert d36 and all(held_open(ln) == (ln.scope == "Building" or ln.level in waiting) for ln in d36), d36
    assert all("at least" in ln.sentence for ln in d36 if ln.minimum)
    assert all(ln.minimum for ln in a.values()) and not any(held_open(ln) for ln in a.values())
    said = S.render_opening_evidence(opened)
    assert "D36 at least " in said and "D36 at least " in S.render_opening_evidence(shut), said


def test_the_chat_gate_binds_an_open_figure_only_when_it_is_said_as_at_least():
    from lib import plan_search as S
    opened = _open_world(True)
    books = S.opening_books(opened)
    n = S._building_count(books.tracks["filed"], next(iter(books.tracks["filed"].families.values())), ["D36"])
    assert n
    assert str(n) not in S.opening_values(f"The building has {n} D36 doors.", books)
    assert str(n) in S.opening_values(f"The building has at least {n} D36 doors.", books)


def test_with_stored_rows_a_person_adds_only_their_own_and_takes_out_what_they_say_is_not_a_tag():
    """The pass stores a row for every tag it read (`counted` on the refusal). Answering must not count a read tag twice,
    and a "no" to a read one takes that one row out."""
    from lib import plan_spot_questions as Q
    g = T._answer_all(T._groups({(2, "D36")})[0], ["yes", "yes", "no", "yes", "yes"])
    db, page_ids = T._evidence(groups=[g])
    sheet, title, _n = T.FLOORS[2]
    for h in db.plan_set_health.docs:
        if h["sheet"] == sheet and h["subject"] == "D36":
            h["counted"] = len(g["read_symbols"])
    for i, (row, sym) in enumerate(zip(T._rows(2, {"D36": len(g["read_symbols"])}), [s for s in g["read_symbols"]] + [None])):
        db.plan_records.docs.append(dict(row, project_id=T.PID, page_id=T.OIDS[2], ordinal=500 + i,
                                         payload=dict(row["payload"], label_at=[sym["x"], sym["y"]])))
    on_page = [r for r in db.plan_records.docs if r.get("page_id") == T.OIDS[2] and r.get("record_type") == "glyph"]
    for r in on_page:                                   # one number per sheet and family: every located row there
        r["payload"] = dict(r["payload"], mech_count=len(on_page))
    with patch.object(server, "db", db), patch.object(server, "_glyph_page_ids", page_ids):
        recs = asyncio.run(server._glyph_evidence(T.PID, "", everything=True))
    on = [r for r in recs if r.get("record_type") == "glyph" and r.get("sheet_number") == sheet and r.get("label") == "D36"]
    assert len(on) == len(g["read_symbols"]) - len(Q.withdrawn_reads(g)) + 4, len(on)
    assert {r["payload"]["mech_count"] for r in on} == {len(on_page) - len(g["read_symbols"]) + len(on)}
    ln = T._line(T.TX.build(recs, [], {}).lines, "D36", "Floor", "2ND")
    assert ln is not None and ln.qty == len(on) and not ln.minimum, ln
