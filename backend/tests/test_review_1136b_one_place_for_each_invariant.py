"""A SECOND independent review of #1136 (10 findings, r1..r10). The first round was patched path by path and the same bug
survived on the next path, so each invariant now lives in ONE function every path goes through:

  A  psq.write_conflict + server._spot_write_answers   every answer write (single, group, any) checks what the person saw
  B  psq.apply_to_records                              the only thing that turns a count on, and where a person's no wins
  C  psq.rebuild_reason + refresh_group                one rebuild decision, answers carried over, derived fields replaced
  D  psq.COUNT_FIELDS                                  the cache key hashes the fields the count-apply reads
  E  list route                                        state, banner and would_finish are computed from ALL refusals

Each test was written to FAIL on 36f20808. Synthetic fixtures only (the repo is public)."""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import spot_post
import asyncio
import copy
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi import HTTPException

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import server  # noqa: E402
import async_fake_mongo as F  # noqa: E402
from lib import plan_openings as op  # noqa: E402
from lib import plan_spot_questions as Q  # noqa: E402
from lib import plan_tag_symbols as pts  # noqa: E402
import test_a_changed_refusal_refreshes_the_group as R  # noqa: E402
import test_a_person_confirms_what_the_drawing_read_cannot_settle as T  # noqa: E402

A = {"id": "uA", "full_name": "Person A", "role": "pm", "company_id": "c1"}
B = {"id": "uB", "full_name": "Person B", "role": "pm", "company_id": "c1"}


def _noaudit(*a, **k):
    return asyncio.sleep(0)


def _stored(db, gid):
    return next(d for d in db["plan_spot_questions"].docs if d["_id"] == gid)


# ── r1: the SINGLE answer route lets a stale screen overwrite another person's answer ─────────────────────────────────

def test_r1_a_stale_floor_complete_answer_on_the_single_route_never_overwrites_a_no():
    g = T._answer_all(T._groups(only={(3, "F1")})[0], ["yes"], complete=None)
    db, _ = T._evidence(groups=[g])
    seen_by_b = Q.answer_stamp(g, Q.COMPLETE)                   # B loaded the list while the floor question was open
    with patch.object(server, "db", db), patch.object(server, "audit_log", _noaudit):
        asyncio.run(server.answer_spot_question(T.PID, g["_id"], Q.COMPLETE,
                                                spot_post.one(server, db, g["_id"], Q.COMPLETE, "no", seen_by_b), current_user=A))
        with pytest.raises(HTTPException) as e:
            asyncio.run(server.answer_spot_question(T.PID, g["_id"], Q.COMPLETE,
                                                    spot_post.one(server, db, g["_id"], Q.COMPLETE, "yes", seen_by_b), current_user=B))
    assert e.value.status_code == 409 and "someone else answered" in e.value.detail
    assert _stored(db, g["_id"])["completeness"]["answer"] == "no"


def test_r1_a_stale_place_answer_on_the_single_route_never_overwrites_a_no_and_a_fresh_one_may_change_it():
    g = T._groups(only={(2, "D36")})[0]
    db, _ = T._evidence(groups=[g])
    sp = g["spots"][0]["id"]
    with patch.object(server, "db", db), patch.object(server, "audit_log", _noaudit):
        asyncio.run(server.answer_spot_question(T.PID, g["_id"], sp, spot_post.one(server, db, g["_id"], sp, "no", ""), current_user=A))
        with pytest.raises(HTTPException) as e:
            asyncio.run(server.answer_spot_question(T.PID, g["_id"], sp, spot_post.one(server, db, g["_id"], sp, "yes", ""), current_user=B))
        assert e.value.status_code == 409
        now_seen = Q.answer_stamp(_stored(db, g["_id"]), sp)
        r = asyncio.run(server.answer_spot_question(T.PID, g["_id"], sp, spot_post.one(server, db, g["_id"], sp, "yes", now_seen), current_user=B))
    assert r["answer"] == "yes" and r["seen"]
    assert next(x for x in _stored(db, g["_id"])["spots"] if x["id"] == sp)["answered_by_name"] == "Person B"


def test_r1_the_list_carries_the_version_each_question_was_saved_at():
    g = T._groups(only={(2, "D36")})[0]
    g = Q.answer_spot(g, g["spots"][0]["id"], "yes", user_id="u", name="n", role="pm", now=T.NOW)
    db, _ = T._evidence(groups=[g])
    with patch.object(server, "db", db), patch.object(server, "_spot_blockers", T._no_blockers):
        out = asyncio.run(server.list_spot_questions(T.PID, current_user=T.MARIA))
    qs = [q for q in out["questions"] if q["tag"] == "D36"]
    assert qs and all("seen" in q or all("seen" in m for m in q["members"]) for q in qs)
    one = next(q for q in qs if q["kind"] == "spot" and q["spot_id"] == g["spots"][0]["id"])
    assert one["seen"] == Q.answer_stamp(g, g["spots"][0]["id"]) != ""


# ── r10: both answer routes accept an answer on a replaced drawing ────────────────────────────────────────────────────

def test_r10_neither_answer_route_accepts_an_answer_on_a_replaced_drawing():
    g = T._groups(only={(3, "F1")})[0]
    db, _ = T._evidence(groups=[g], index_hash="NEW" + "0" * 29)

    async def pages(_pid, **_how):
        return [("filed", [dict(d) for d in db.document_page_index.docs])], {}
    with patch.object(server, "db", db), patch.object(server, "_glyph_pages", pages), patch.object(server, "audit_log", _noaudit):
        for spot in (g["spots"][0]["id"], Q.COMPLETE):
            with pytest.raises(HTTPException) as e:
                asyncio.run(server.answer_spot_question(T.PID, g["_id"], spot, spot_post.one(server, db, g["_id"], spot, "yes", ""), current_user=T.MARIA))
            assert e.value.status_code == 409 and "replaced" in e.value.detail
        gs = T._groups(only={(2, "D36")})[0]
        db["plan_spot_questions"].docs.append(copy.deepcopy(gs))
        members = [{"group_id": g["_id"], "spot_id": g["spots"][0]["id"], "seen": ""},
                   {"group_id": gs["_id"], "spot_id": gs["spots"][0]["id"], "seen": ""}]
        with pytest.raises(HTTPException) as e:
            asyncio.run(server.answer_spot_questions_many(T.PID, spot_post.many(server, db, members, "yes"), current_user=T.MARIA))
        assert e.value.status_code == 409
    assert all(sp.get("answer") is None for sp in _stored(db, g["_id"])["spots"])


# ── r3: a person's no is overruled when the refusal is gone ───────────────────────────────────────────────────────────

def _no_then_pass_reads_all():
    g = T._groups(only={(2, "D36")})[0]                         # 9 read of 14 printed, 5 places asked
    g = T._answer_all(g, ["no", "yes", "yes", "yes", "yes"])    # the first place is NOT a D36 (one person's no)
    db, page_ids = T._evidence(groups=[g])
    db.plan_set_health.docs[:] = [h for h in db.plan_set_health.docs
                                  if not (h.get("subject") == "D36" and h.get("sheet") == "A-102.00")]
    first = g["spots"][0]
    rows = T._rows(2, {"D36": 14})
    for i, r in enumerate(rows):
        r["ordinal"] = 5000 + i
        if i == 0:                                   # the pass now reads a symbol exactly where the person said no
            r["payload"]["label_at"] = [first["x"], first["y"]]
            r["payload"]["symbol_at"] = [first["x"], first["y"]]
            r["payload"]["symbol_bbox"] = [first["x"] - 10, first["y"] - 5, first["x"] + 10, first["y"] + 5]
        db.plan_records.docs.append(dict(r, project_id=T.PID))
    return g, db, page_ids


def test_r3_a_no_blocks_the_count_when_the_refusal_disappeared_and_the_conflict_is_shown():
    g, db, page_ids = _no_then_pass_reads_all()
    async def pages(_pid, **_how):
        return [("filed", [dict(d) for d in db.document_page_index.docs])], {}
    with patch.object(server, "db", db), patch.object(server, "_glyph_page_ids", page_ids), \
            patch.object(server, "_glyph_pages", pages), patch.object(server, "_spot_blockers", T._no_blockers):
        recs = asyncio.run(server._glyph_evidence(T.PID, "", everything=True))
        lst = asyncio.run(server.list_spot_questions(T.PID, current_user=T.MARIA))
    d36 = [r for r in recs if r.get("record_type") == "glyph" and r.get("label") == "D36" and str(r.get("page_id")) == T.OIDS[2]]
    assert d36 == [], f"{len(d36)} D36 rows still counted over a person's no"
    ref = [r for r in recs if r.get("record_type") == "set_health" and r.get("kind") == Q.KIND
           and r.get("subject") == "D36" and r.get("sheet") == "A-102.00"]
    assert ref and "said no" in ref[0]["detail"], ref
    assert not [r for r in lst["summary"]["read_by_app"] if r["sheet"] == "A-102.00"], "shown as read by the app"
    assert any(n["sheet"] == "A-102.00" and "said no" in n["why"] for n in lst["summary"]["not_asked"])
    assert "whole building" not in (lst["summary"]["banner"] or "")


def test_r3_the_count_apply_is_the_one_place_a_person_count_turns_on_and_it_agrees_with_the_screen():
    g = T._groups(only={(3, "F1")})[0]
    g = T._answer_all(g, ["yes"])
    assert Q.confirmed_count(g) == 16
    db, page_ids = T._evidence(groups=[g])
    with patch.object(server, "db", db), patch.object(server, "_glyph_page_ids", page_ids):
        recs = asyncio.run(server._glyph_evidence(T.PID, "", everything=True))
    mine = [r for r in recs if r.get("record_type") == "glyph" and r.get("label") == "F1" and str(r.get("page_id")) == T.OIDS[3]]
    assert len(mine) == Q.confirmed_count(g)


# ── r6: the wrong shape counted as "read by the app" ──────────────────────────────────────────────────────────────────

def _wrong_shape_page():
    def w(t, cx, cy):
        return (t, cx - 4, cy - 3, cx + 4, cy + 3, "ltr")
    finish = [(100.0, 100.0), (300.0, 100.0), (500.0, 100.0)]     # floor-finish tags F1 in rectangles
    doors = [(200.0, 400.0), (600.0, 400.0)]                      # the F1 DOOR tags (hexagon), outline not read
    page = SimpleNamespace(drawings=[], directed_word_boxes=[w("F1", x, y) for x, y in finish + doors], _box=(0, 0, 800, 600),
                           width=800.0, height=600.0, rotation=0, close=lambda: None)
    syms = [{"text": "F1", "x": x, "y": y, "box": (x - 10, y - 6, x + 10, y + 6), "shape": "rect", "table": False} for x, y in finish]
    return page, syms


def test_r6_symbols_in_another_shape_than_the_schedules_are_never_counted_by_the_questions():
    page, syms = _wrong_shape_page()
    fams = {"DOOR SCHEDULE": {"tags": ["F1"], "shapes": {"F1": "hex"}, "form": "panels_text"}}
    with patch.object(op, "tag_symbols_of", lambda pg: {"symbols": [dict(s) for s in syms], "why": None}), \
            patch.object(op, "ocr_symbols_of", lambda pg, f: {"symbols": [], "unread": [], "other": []}):
        got = op.layerless_records(page, fams, {"F1": "DOOR SCHEDULE"}, None, None)
    item = dict(op._count_refused_health(got, "A-103.00", "filed")[0])
    with patch("lib.plan_page.open_page", lambda *a, **k: page), \
            patch.object(pts, "tag_symbols", lambda pg, **k: {"symbols": [dict(s) for s in syms], "why": None}):
        live = server._spot_read_page("x.pdf", 1, ["F1"], fams)["F1"]
    pg = {"file_id": "f", "file_hash": "h", "page_number": 3, "sheet_number": "A-103.00", "sheet_title": "3RD FLOOR PLAN"}
    g = Q.build_group("p", item, pg, "DOOR SCHEDULE", live, now=T.NOW)
    # the group's read figures are the pass's own: what it counts + what it accounts for = the refusal's "read" number
    assert len(g["read_symbols"]) + g["accounted_n"] == g["symbols_read_n"], (len(g["read_symbols"]), g["accounted_n"], g["symbols_read_n"])
    assert g["status"] == Q.READY and g["read_symbols"] == []
    assert [s["aside"]["reason"] for s in g["spots"] if s.get("aside")], "the other-shape marks were not set aside to be asked about"
    for sp in g["spots"]:
        g = Q.answer_spot(g, sp["id"], "no" if sp.get("aside") else "yes", user_id="u", name="Maria", role="pm", now=T.NOW)
    g = Q.answer_spot(g, Q.COMPLETE, "yes", user_id="u", name="Maria", role="pm", now=T.NOW)
    assert Q.confirmed_count(g) == 2, "three floor-finish tags were confirmed as F1 doors"


# ── r4 / r5 / r9: the group-state recompute ───────────────────────────────────────────────────────────────────────────

def test_r4_a_read_that_failed_once_is_retried_and_never_sticks():
    db, _ = T._evidence(groups=[])
    R._prepare(db, {}, T._page(2))                              # the read fails this once
    d = next(x for x in db["plan_spot_questions"].docs if x["tag"] == "D36")
    assert d["status"] == Q.UNMATCHED
    R._prepare(db, T._live(2, "D36", 9, 14), T._page(2))        # the page reads fine now; the refusal is unchanged
    d = next(x for x in db["plan_spot_questions"].docs if x["tag"] == "D36")
    assert d["status"] == Q.READY and len(d["spots"]) == 5, (d["status"], d.get("unmatched_reason"))
    assert "read_failed" not in d


def test_r5_a_group_made_by_an_older_reader_is_rebuilt_and_loses_its_phantom_place():
    g = T._groups(only={(2, "D36")})[0]
    first = g["spots"][0]["id"]
    g = Q.answer_spot(g, first, "yes", user_id="u", name="Maria", role="pm", now=T.NOW)
    ph = {"id": Q.spot_id(g["_id"], 1900.0, 320.0), "x": 1900.0, "y": 320.0, "answer": None, "extra": True, "look": None}
    g["spots"].append(ph)
    g.pop("reader_version", None)                               # what main's reader stored: no version
    db, _ = T._evidence(groups=[g])
    R._prepare(db, T._live(2, "D36", 9, 14), T._page(2))
    d = _stored(db, g["_id"])
    assert d["status"] == Q.READY and ph["id"] not in [x["id"] for x in d["spots"]]
    assert len(d["read_symbols"]) + len(d["spots"]) <= d["printed_n"]
    assert d["reader_version"] == Q.READER_VERSION
    assert next(x for x in d["spots"] if x["id"] == first)["answer"] == "yes", "an answer was lost by the rebuild"


def test_r9_a_stale_conflict_flag_is_removed_when_the_conflict_is_gone_and_an_earlier_no_is_never_asked_fresh():
    g = T._groups(only={(2, "D36")})[0]
    first = g["spots"][0]
    g = Q.answer_spot(g, first["id"], "no", user_id="u", name="Maria", role="pm", now=T.NOW)
    db, _ = T._evidence(groups=[g])

    def set_refusal(read, printed, extra=""):
        for h in db.plan_set_health.docs:
            if h.get("subject") == "D36" and h.get("sheet") == "A-102.00":
                h["detail"] = T._health(2, "D36", read, printed)["detail"] + extra
    live = T._live(2, "D36", 9, 14)
    live["read"].append({"x": first["x"], "y": first["y"], "box": (first["x"] - 10, first["y"] - 5, first["x"] + 10, first["y"] + 5),
                         "shape": "rect", "text": "D36"})
    live["unseated"] = live["unseated"][1:]
    set_refusal(10, 14)
    R._prepare(db, live, T._page(2))
    d = _stored(db, g["_id"])
    # the app reads the place a person said no to: it is a place IN DISPUTE, asked again, never a dead end
    assert d["status"] == Q.READY and [x["id"] for x in Q.disputed_spots(d)] == [first["id"]]
    assert Q.confirmed_count(d) is None and Q.state(d) == "open"
    set_refusal(9, 14, " (re-read)")
    R._prepare(db, T._live(2, "D36", 9, 14), T._page(2))
    d = _stored(db, g["_id"])
    assert d["status"] == Q.READY and "person_no_overruled" not in d and "unmatched_reason" not in d
    again = next(x for x in d["spots"] if x["id"] == first["id"])
    assert again["answer"] == "no", "the earlier no was asked fresh"
    for sp in d["spots"]:
        if sp.get("answer") not in ("yes", "no"):
            d = Q.answer_spot(d, sp["id"], "yes", user_id="u2", name="Ken", role="pm", now=T.NOW)
    d = Q.answer_spot(d, Q.COMPLETE, "yes", user_id="u2", name="Ken", role="pm", now=T.NOW)
    assert Q.confirmed_count(d) == 13 and "confirmed by a person" in Q.provenance(d)


# ── r7: the cache key ─────────────────────────────────────────────────────────────────────────────────────────────────

def test_r7_the_takeoff_cache_key_changes_when_the_floor_complete_answer_does():
    def _find(self, flt=None, projection=None, **kw):
        docs = [d for d in self.docs if F.matches(d, flt)]
        if projection and all(v for v in projection.values()):
            keep = set(projection) | {"_id"}
            docs = [{k: v for k, v in d.items() if k in keep} for d in docs]
        return F._Cursor(docs)
    g = T._answer_all(T._groups(only={(3, "F1")})[0], ["yes"])
    db, _ = T._evidence(groups=[g])
    with patch.object(F.AsyncFakeCollection, "find", _find), patch.object(server, "db", db):
        a = asyncio.run(server._takeoff_summary_fingerprint(T.PID))
        doc = db["plan_spot_questions"].docs[0]
        later = Q.answer_spot(doc, Q.COMPLETE, "no", user_id="uB", name="B", role="pm", now=T.NOW)
        doc.update(completeness=later["completeness"], updated_at=later["updated_at"])
        b = asyncio.run(server._takeoff_summary_fingerprint(T.PID))
    assert a != b


def test_r7_changing_any_field_of_a_question_changes_the_cache_key():
    """No hand-kept list of fields: the key reads each group whole, so whatever `confirmed_count` or the apply reads
    today or tomorrow is in it."""
    g = T._answer_all(T._groups(only={(3, "F1")})[0], ["yes"])
    db, _ = T._evidence(groups=[g])
    stored = db["plan_spot_questions"].docs
    with patch.object(server, "db", db), patch.object(server, "_spot_blockers", T._no_blockers):
        before = asyncio.run(server._takeoff_summary_fingerprint(T.PID))
        fields = sorted((set(stored[0]) | {"outlines_reconciled", "a_field_added_later"}) - {"_id", "project_id"})
        assert {"outlines_reconciled", "read_symbols", "spots", "printed_n"} <= set(fields)
        whole = copy.deepcopy(stored[0])
        for f in fields:
            stored[0].clear()
            stored[0].update(copy.deepcopy(whole), **{f: "changed"})
            assert asyncio.run(server._takeoff_summary_fingerprint(T.PID)) != before, f
    # and one such field does change the count: a floor with nothing found is a confirmed 0 only where the sheet reconciles
    none = dict(whole, read_symbols=[], spots=[dict(s, answer="no") for s in whole["spots"]])
    assert (Q.confirmed_count(dict(none, outlines_reconciled=True)), Q.confirmed_count(dict(none, outlines_reconciled=False))) == (0, None)


# ── r2 / r8: state, banner and would_finish from ALL refusals ────────────────────────────────────────────────────────

def _unparse(db, sheets):
    for h in db.plan_set_health.docs:
        if h.get("subject") == "D36" and h.get("sheet") in sheets:
            h["detail"] = h["detail"].replace("tag symbol(s) read, 14 printed", "tag symbol(s) read, None printed")


def test_r2_a_refusal_in_words_nobody_can_read_still_blocks_the_whole_building_promise():
    db, _ = T._evidence(groups=T._groups(only={(2, "D36")}))
    _unparse(db, ("A-103.00", "A-104.00"))
    with patch.object(server, "db", db), patch.object(server, "_spot_blockers", T._no_blockers):
        out = asyncio.run(server.list_spot_questions(T.PID, current_user=T.MARIA))
    assert "D36" not in out["summary"]["would_finish"]["building"]
    assert "whole building" not in (out["summary"]["banner"] or "") or "D36" not in out["summary"]["banner"].split("whole building")[0]
    q = next(q for q in out["questions"] if q["tag"] == "D36")
    assert "whole-building total" not in q["finishes"]
    assert out["summary"]["not_asked"]


def test_r8_when_every_refusal_left_is_unreadable_the_state_is_not_none_and_the_screen_does_not_say_it_read_every_tag():
    db, _ = T._evidence(groups=[])
    for h in db.plan_set_health.docs:
        if h.get("kind") == "tag_count_refused":
            h["detail"] = h["detail"].replace(" printed outside", "X printed outside")
            import re as _re
            h["detail"] = _re.sub(r"\d+X printed", "None printed", h["detail"])
    with patch.object(server, "db", db), patch.object(server, "_spot_blockers", T._no_blockers):
        out = asyncio.run(server.list_spot_questions(T.PID, current_user=T.MARIA))
    assert out["summary"]["not_asked"], "the refusals are not named"
    assert out["state"] != "none"


# ── Baily audit (A-106): a schedule printed on the plan sheet is not a printed place of its mark ─────────────────────────

def _rule(y, x0=60.0, x1=420.0):
    return {"rect": (x0, y, x1, y), "colour": (0, 0, 0), "width": 0.6, "items": [("l", (x0, y), (x1, y))]}


def _roof_sheet(rows=2, with_rules=True):
    """Two real W0 hexagon tags on the parapet, and a window schedule printed on the same sheet under a TAG header: no rules
    round its cells. `rows` of the schedule list W0."""
    def w(t, cx, cy):
        return (t, cx - 8, cy - 3, cx + 8, cy + 3, "ltr")
    real = [(300.0, 100.0), (700.0, 100.0)]
    sched = [w("TAG", 100, 500), w("SIZE", 180, 500), w("TYPE", 260, 500), w("NOTES", 340, 500)]
    for i in range(rows):
        y = 520 + 20 * i
        sched += [w("W0", 100, y), w("20\"X60\"", 180, y), w("FIXED", 260, y), w("PARAPET", 340, y)]
    sched += [w("W1", 100, 520 + 20 * rows), w("36\"X48\"", 180, 520 + 20 * rows), w("DH", 260, 520 + 20 * rows)]
    # the schedule is ruled like Baily's: long rules above and below each row, its cells set in a bigger size than the tag's
    # Baily's smoke-vent table is a RULED GRID with its head in the first cell: a rule above the head row, one under each row,
    # and a vertical rule on each side of every column
    ys = [490.0 + 20 * i for i in range(rows + 3)]
    rules = [_rule(y) for y in ys] if with_rules else []
    if with_rules:
        rules += [{"rect": (x, ys[0], x, ys[-1]), "colour": (0, 0, 0), "width": 0.6, "items": [("l", (x, ys[0]), (x, ys[-1]))]}
                  for x in (60.0, 140.0, 220.0, 300.0, 420.0)]
    sched = [(t, x0, y0 - 2, x1, y1 + 4, d) if y0 > 400 and t != "W0" else (t, x0, y0, x1, y1, d) for t, x0, y0, x1, y1, d in sched]
    page = SimpleNamespace(drawings=rules, directed_word_boxes=[w("W0", x, y) for x, y in real] + sched, _box=(0, 0, 1000, 800),
                           width=1000.0, height=800.0, rotation=0, close=lambda: None)
    syms = [{"text": "W0", "x": x, "y": y, "box": (x - 12, y - 10, x + 12, y + 10), "shape": "hex", "table": False} for x, y in real]
    return page, syms


def test_baily_a106_schedule_rows_on_the_plan_sheet_are_printed_places_that_are_asked_about():
    """NOTHING ON A PLAN SHEET IS DROPPED AUTOMATICALLY: the smoke-vent table's two W0 rows are census places (4 printed: 2 tags
    + 2 rows), they stand in a table-like region, and the question flow offers them ("a tag on the plan, or a row of a table?")"""
    page, syms = _roof_sheet()
    assert len(pts.printed_places(page, ["W0"])["W0"]) == 4
    assert len(pts.unseated_labels(page, syms, ["W0"])["W0"]) == 2
    words, _n = pts.word_frame(page)
    rows = [b for b in words if b[0] == "W0" and b[2] > 400]
    assert len(rows) == 2 and all(pts.table_place(b, pts.proven_schedule_regions(page)) for b in rows)


def test_baily_a106_the_roof_is_asked_not_confirmed_at_two():
    page, syms = _roof_sheet()
    fams = {"WINDOW SCHEDULE": {"tags": ["W0", "W1"], "shapes": {"W0": "hex", "W1": "hex"}, "form": "panels_text"}}
    with patch.object(op, "tag_symbols_of", lambda pg: {"symbols": [dict(s) for s in syms], "why": None}), \
            patch.object(op, "ocr_symbols_of", lambda pg, f: {"symbols": [], "unread": [], "other": []}):
        got = op.layerless_records(page, fams, {"W0": "WINDOW SCHEDULE", "W1": "WINDOW SCHEDULE"}, None, None)
    assert "W0" in {c["tag"] for c in got.get("count_refused") or []}, got.get("count_numbers")
    assert got["count_numbers"]["W0"]["printed"] == 4 and got["count_numbers"]["W0"]["symbols_read"] == 2
    assert sum(r["tag"] == "W0" for r in got["records"]["WINDOW SCHEDULE"]) == 2        # both read ones kept, not confirmed


def test_baily_a106_a_symbol_in_the_schedule_column_is_a_table_symbol_and_a_plan_tag_with_a_head_above_is_not():
    page, _syms = _roof_sheet()
    boxes, _n = pts.word_frame(page)
    sched_w0 = next(b for b in boxes if b[0] == "W0" and b[2] > 400)
    plan_w0 = next(b for b in boxes if b[0] == "W0" and b[2] < 200)
    regions = pts.proven_schedule_regions(page)
    assert pts.table_place(sched_w0, regions) and not pts.table_place(plan_w0, regions)       # a HINT: both stay in the census
    # a plan tag with a "TAG" word somewhere above it in its column but no row of words beside it is still a tag on the plan
    lone = SimpleNamespace(directed_word_boxes=[("TAG", 92, 50, 108, 56, "ltr"), ("W0", 92, 97, 108, 103, "ltr")], drawings=[],
                           _box=(0, 0, 1000, 800), width=1000.0, height=800.0, rotation=0, close=lambda: None)
    assert len(pts.printed_places(lone, ["W0"])["W0"]) == 1
