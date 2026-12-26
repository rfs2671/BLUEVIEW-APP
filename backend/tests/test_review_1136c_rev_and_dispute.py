"""THIRD independent review of #1136, the two P2s and the minor.

  P2  a false 409 when changing your OWN answer: the stamp was a timezone-aware microsecond time; Mongo gives back a naive
      millisecond one, so it never matched (the fake db hid it). The stamp is now an integer `rev` on the answer.
  P2  a person's no that the app later reads withdrew the floor for good and nothing in the app could settle it: the place is
      now asked again with both readings (Yes/No), the latest deliberate answer wins and is recorded with who and when, and
      until then the floor says "N read by the app, 1 in dispute".
  minor  the rollback of a failed group write put back only spots/completeness/updated_at.
Written to FAIL on 359a31ce. Synthetic fixtures only (the repo is public)."""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import spot_post
import asyncio
import copy
import sys
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import bson
import pytest
from fastapi import HTTPException

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import server  # noqa: E402
from lib import plan_spot_questions as Q  # noqa: E402
import test_a_changed_refusal_refreshes_the_group as R  # noqa: E402
import test_a_person_confirms_what_the_drawing_read_cannot_settle as T  # noqa: E402

A = {"id": "uA", "full_name": "Person A", "role": "pm", "company_id": "c1"}
B = {"id": "uB", "full_name": "Person B", "role": "pm", "company_id": "c1"}
NOW = datetime(2026, 12, 22, 9, 30, 15, 123456, tzinfo=timezone.utc)


def _noaudit(*a, **k):
    return asyncio.sleep(0)


def _through_mongo(doc):
    """What the database gives back: BSON keeps milliseconds and drops the time zone."""
    return bson.decode(bson.encode(doc))


def _stored(db, gid):
    return next(d for d in db["plan_spot_questions"].docs if d["_id"] == gid)


# ── P2: the stamp survives the database ─────────────────────────────────────────────────────────────────────────

def test_the_stamp_of_an_answer_is_the_same_after_a_round_trip_through_bson():
    g = T._groups(only={(2, "D36")})[0]
    sp = g["spots"][0]["id"]
    g = Q.answer_spot(g, sp, "yes", user_id="uA", name="Person A", role="pm", now=NOW)
    back = _through_mongo(g)
    assert Q.answer_stamp(back, sp) == Q.answer_stamp(g, sp) != ""
    assert Q.write_conflict(back, sp, Q.answer_stamp(g, sp)) is None, "a person changing their own answer got a false 409"
    c = Q.answer_spot(back, Q.COMPLETE, "yes", user_id="uA", name="Person A", role="pm", now=NOW) if all(
        s.get("answer") for s in back["spots"]) else None
    if c is not None:
        assert Q.answer_stamp(_through_mongo(c), Q.COMPLETE) == Q.answer_stamp(c, Q.COMPLETE)


def test_changing_your_own_answer_through_the_route_on_a_real_bson_store():
    """The route answers, the document is stored as the database would give it back (milliseconds, no zone), and the person's
    next change - on the stamp the route handed back - is accepted."""
    g = T._groups(only={(2, "D36")})[0]
    sp = g["spots"][0]["id"]
    db, _ = T._evidence(groups=[g])
    with patch.object(server, "db", db), patch.object(server, "audit_log", _noaudit):
        r1 = asyncio.run(server.answer_spot_question(T.PID, g["_id"], sp, spot_post.one(server, db, g["_id"], sp, "no", ""), current_user=A))
        docs = db["plan_spot_questions"].docs
        docs[:] = [_through_mongo(d) if d["_id"] == g["_id"] else d for d in docs]
        r2 = asyncio.run(server.answer_spot_question(T.PID, g["_id"], sp, spot_post.one(server, db, g["_id"], sp, "yes", r1["seen"]), current_user=A))
    assert r2["answer"] == "yes"
    assert next(x for x in _stored(db, g["_id"])["spots"] if x["id"] == sp)["answer"] == "yes"


def test_a_write_to_one_place_does_not_make_another_places_screen_stale():
    g = T._groups(only={(2, "D36")})[0]
    a, b = g["spots"][0]["id"], g["spots"][1]["id"]
    db, _ = T._evidence(groups=[g])
    with patch.object(server, "db", db), patch.object(server, "audit_log", _noaudit):
        asyncio.run(server.answer_spot_question(T.PID, g["_id"], a, spot_post.one(server, db, g["_id"], a, "yes", ""), current_user=A))
        r = asyncio.run(server.answer_spot_question(T.PID, g["_id"], b, spot_post.one(server, db, g["_id"], b, "yes", ""), current_user=B))
    assert r["answer"] == "yes"
    assert _stored(db, g["_id"])["rev"] == 2


def test_the_revision_goes_up_on_every_write_and_never_down():
    g = T._groups(only={(2, "D36")})[0]
    revs = []
    for i, sp in enumerate(g["spots"][:3]):
        g = Q.answer_spot(g, sp["id"], "yes", user_id="u", name="n", role="pm", now=NOW)
        revs.append(g["rev"])
    assert revs == [1, 2, 3]


# ── minor: the rollback puts back every field the write touched ───────────────────────────────────────────────────

def test_a_failed_group_write_puts_back_every_field_including_earlier_completeness_and_rev():
    g1 = T._groups(only={(2, "D36")})[0]
    g1 = T._answer_all(g1, ["yes"] * len(g1["spots"]), complete="yes")        # floor confirmed: the next answer reopens it
    g2 = T._groups(only={(3, "F1")})[0]
    g2 = T._answer_all(g2, ["yes"] * len(g2["spots"]), complete="yes")
    assert g1["completeness"] and g2["completeness"]
    db, _ = T._evidence(groups=[g1, g2])
    before = copy.deepcopy([_stored(db, g1["_id"]), _stored(db, g2["_id"])])
    coll = db["plan_spot_questions"]
    real_update = coll.update_one
    calls = {"n": 0}

    async def flaky(filt, upd, *a, **k):
        # the second group's compare-and-set always loses (somebody else wrote): the first group's write must be undone
        if filt.get("_id") == g2["_id"] and "status" in filt:
            return type("R", (), {"matched_count": 0})()
        calls["n"] += 1
        return await real_update(filt, upd, *a, **k)
    coll.update_one = flaky
    members = [{"group_id": g1["_id"], "spot_id": g1["spots"][0]["id"], "seen": Q.answer_stamp(g1, g1["spots"][0]["id"]),
                "verdict": Q.V_NOT_TAG},
               {"group_id": g2["_id"], "spot_id": g2["spots"][0]["id"], "seen": Q.answer_stamp(g2, g2["spots"][0]["id"]),
                "verdict": Q.V_NOT_TAG}]
    shown = Q.shown_hash(*Q.posted_kind({g1["_id"]: g1, g2["_id"]: g2}, members, many=True))
    with patch.object(server, "db", db), patch.object(server, "audit_log", _noaudit):
        with pytest.raises(HTTPException):
            asyncio.run(server._spot_write_answers(T.PID, members, A, shown=shown, many=True, via=Q.VIA_GROUP))
    after = [_stored(db, g1["_id"]), _stored(db, g2["_id"])]
    for b, a in zip(before, after):
        assert b == a, {k: (b.get(k), a.get(k)) for k in set(b) | set(a) if b.get(k) != a.get(k)}


# ── P2: a place in dispute is asked again, and the answer settles it ──────────────────────────────────────────────

def _disputed_group():
    """D36 on A-102: a person said NO to the first place; the app now reads a symbol exactly there."""
    g = T._groups(only={(2, "D36")})[0]
    first = g["spots"][0]
    g = Q.answer_spot(g, first["id"], "no", user_id="uA", name="Person A", role="pm", now=NOW)
    live = T._live(2, "D36", 9, 14)
    live["read"].append({"x": first["x"], "y": first["y"], "box": (first["x"] - 10, first["y"] - 5, first["x"] + 10, first["y"] + 5),
                         "shape": "rect", "text": "D36"})
    live["unseated"] = live["unseated"][1:]
    db, _ = T._evidence(groups=[g])
    for h in db.plan_set_health.docs:
        if h.get("subject") == "D36" and h.get("sheet") == "A-102.00":
            h["detail"] = T._health(2, "D36", 10, 14)["detail"]
    R._prepare(db, live, T._page(2))
    return db, _stored(db, g["_id"]), first


def test_the_place_a_person_said_no_to_that_the_app_now_reads_is_asked_again_not_dropped():
    db, d, first = _disputed_group()
    assert d["status"] == Q.READY, d.get("unmatched_reason")
    assert [x["id"] for x in Q.disputed_spots(d)] == [first["id"]]
    assert Q.confirmed_count(d) is None and Q.provenance(d) == "" and Q.state(d) == "open"
    with patch.object(server, "db", db), patch.object(server, "_spot_blockers", T._no_blockers):
        out = asyncio.run(server.list_spot_questions(T.PID, current_user=T.MARIA))
    q = next(q for q in out["questions"] if q.get("spot_id") == first["id"])
    assert q["question"].startswith("You said this is not a D36") and "the app reads one here" in q["question"]
    assert q["answer"] is None and q["dispute"]["earlier_answer"] == "no"
    assert set(q["buttons"]) >= {"yes", "no"}


def test_the_latest_deliberate_answer_wins_and_the_earlier_one_stays_on_record():
    db, d, first = _disputed_group()
    with patch.object(server, "db", db), patch.object(server, "audit_log", _noaudit):
        r = asyncio.run(server.answer_spot_question(T.PID, d["_id"], first["id"],
                                                    spot_post.one(server, db, d["_id"], first["id"], "yes", Q.answer_stamp(d, first["id"])), current_user=B))
    d = _stored(db, d["_id"])
    sp = next(x for x in d["spots"] if x["id"] == first["id"])
    assert r["answer"] == "yes" and sp["answer"] == "yes"
    assert sp["answered_by_name"] == "Person B" and sp["answered_at"]                       # the latest, with who and when
    assert sp["redecided"]["earlier_answer"] == "no" and sp["redecided"]["earlier_by"] == "Person A"   # the earlier one
    assert not Q.disputed_spots(d)
    # the app's symbol on that place counts ONCE (the person agreed with it): every other place answered yes, floor confirmed
    for s_ in d["spots"]:
        if s_.get("answer") not in ("yes", "no"):
            d = Q.answer_spot(d, s_["id"], "yes", user_id="u", name="n", role="pm", now=NOW)
    d = Q.answer_spot(d, Q.COMPLETE, "yes", user_id="u", name="n", role="pm", now=NOW)
    n_yes = len([s_ for s_ in d["spots"] if s_["answer"] == "yes"])
    assert Q.confirmed_count(d) == len(d["read_symbols"]) + n_yes - 1, "the app's symbol and the person's yes counted the place twice"


def test_a_no_said_again_withdraws_the_apps_symbol_from_the_count_and_is_never_a_dispute_again():
    db, d, first = _disputed_group()
    d = Q.answer_spot(d, first["id"], "no", user_id="uB", name="Person B", role="pm", now=NOW)
    assert not Q.disputed_spots(d) and len(Q.withdrawn_reads(d)) == 1
    for s_ in d["spots"]:
        if s_.get("answer") not in ("yes", "no"):
            d = Q.answer_spot(d, s_["id"], "yes", user_id="u", name="n", role="pm", now=NOW)
    d = Q.answer_spot(d, Q.COMPLETE, "yes", user_id="u", name="n", role="pm", now=NOW)
    others = len(d["read_symbols"]) - 1
    assert Q.confirmed_count(d) == others + len([s_ for s_ in d["spots"] if s_["answer"] == "yes"])
    # a rebuild of the group keeps it settled
    again = Q.refresh_group(d, dict(d, spots=[s_ for s_ in d["spots"] if s_["id"] != first["id"]]))
    assert not Q.disputed_spots(again)


def test_a_dispute_whose_floor_has_no_refusal_left_is_asked_in_the_list_and_answerable():
    """The app counts the tag itself now (no refusal), and a person's no stands against one of its rows."""
    from test_review_1136b_one_place_for_each_invariant import _no_then_pass_reads_all
    g, db, page_ids = _no_then_pass_reads_all()
    first = g["spots"][0]

    async def pages(_pid, **_how):
        return [("filed", [dict(d) for d in db.document_page_index.docs])], {}
    with patch.object(server, "db", db), patch.object(server, "_glyph_page_ids", page_ids), patch.object(server, "_glyph_pages", pages), \
            patch.object(server, "_spot_blockers", T._no_blockers), patch.object(server, "audit_log", _noaudit):
        lst = asyncio.run(server.list_spot_questions(T.PID, current_user=T.MARIA))
        q = next((q for q in lst["questions"] if q.get("spot_id") == first["id"]), None)
        assert q is not None, "nothing in the app can settle the place a person said no to"
        assert q["question"].startswith("You said this is not a D36")
        assert any("1 in dispute" in n["why"] for n in lst["summary"]["not_asked"]), lst["summary"]["not_asked"]
        asyncio.run(server.answer_spot_question(T.PID, g["_id"], first["id"], spot_post.one(server, db, g["_id"], first["id"], "yes", q["seen"]), current_user=B))
        recs = asyncio.run(server._glyph_evidence(T.PID, "", everything=True))
        lst2 = asyncio.run(server.list_spot_questions(T.PID, current_user=T.MARIA))
    d36 = [r for r in recs if r.get("record_type") == "glyph" and r.get("label") == "D36" and str(r.get("page_id")) == T.OIDS[2]]
    assert len(d36) == 14, f"the person agreed with the app and {len(d36)} of 14 are counted"
    assert not [q for q in lst2["questions"] if q.get("spot_id") == first["id"]]


def test_a_no_said_again_withdraws_only_that_row_from_the_takeoff():
    from test_review_1136b_one_place_for_each_invariant import _no_then_pass_reads_all
    g, db, page_ids = _no_then_pass_reads_all()
    first = g["spots"][0]

    async def pages(_pid, **_how):
        return [("filed", [dict(d) for d in db.document_page_index.docs])], {}
    with patch.object(server, "db", db), patch.object(server, "_glyph_page_ids", page_ids), patch.object(server, "_glyph_pages", pages), \
            patch.object(server, "_spot_blockers", T._no_blockers), patch.object(server, "audit_log", _noaudit):
        seen = Q.answer_stamp(_stored(db, g["_id"]), first["id"])
        asyncio.run(server.answer_spot_question(T.PID, g["_id"], first["id"], spot_post.one(server, db, g["_id"], first["id"], "no", seen), current_user=B))
        recs = asyncio.run(server._glyph_evidence(T.PID, "", everything=True))
    d36 = [r for r in recs if r.get("record_type") == "glyph" and r.get("label") == "D36" and str(r.get("page_id")) == T.OIDS[2]]
    assert len(d36) == 13, f"{len(d36)}: the person said no twice to one place and 14 were counted, or the whole floor was withdrawn"
