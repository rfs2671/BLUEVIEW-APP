"""An independent review of #1136 at 2b6b90e3 (7 findings; Codex was at its limit). Each test was written to FAIL on that
commit. Synthetic fixtures only (the repo is public).

P1-1 the question flow never asks about more places than the pass printed
P1-2 a floor-complete answer never overwrites an answer saved after the list was loaded
P1-3 a person's "no" always wins over the app's later reading
P2-4 "the app now reads every one itself" is said only when the refusal is really gone, not when its words stop parsing
P2-5 a table-like refusal (a tag over tile lines) is askable or says why it is not
P2-6 an unmatched or unaskable group is looked at again when the refusal moves
P2-7 a re-uploaded drawing retires the groups made from the old one; no picture is cut from another file"""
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
from async_fake_mongo import AsyncFakeDB  # noqa: E402
from lib import plan_spot_questions as Q  # noqa: E402
from lib import plan_tag_symbols as pts  # noqa: E402
from test_a_person_confirms_what_the_drawing_read_cannot_settle import (  # noqa: E402
    PID, NOW, MARIA, _evidence, _groups, _health, _live, _page, _no_blockers, FAMILY)
import test_a_changed_refusal_refreshes_the_group as R  # noqa: E402
import test_a_group_answer_never_exceeds_the_route_limit_and_is_all_or_nothing as H  # noqa: E402

NOW2 = datetime(2026, 12, 22, 9, 0, tzinfo=timezone.utc)


def _w(text, cx, cy, d="ltr"):
    return (text, cx - 3, cy - 4, cx + 3, cy + 4, d)


def _page_of_words(boxes, drawings=()):
    return SimpleNamespace(drawings=list(drawings), directed_word_boxes=list(boxes), _box=(0, 0, 800, 600),
                           width=800.0, height=600.0, close=lambda: None)


def _rule(y, x0=200.0, x1=420.0):
    return {"rect": (x0, y, x1, y), "colour": (0, 0, 0), "width": 0.6, "items": [("l", (x0, y), (x1, y))]}


# ── P1-1 ────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_stacked_split_tags_are_two_places_in_the_question_flow_as_in_the_pass():
    boxes = [_w("S", 100, 95), _w("36", 100, 104), _w("S", 100, 115), _w("36", 100, 124)]
    miss = pts.unseated_labels(_page_of_words(boxes), [], ["S36"])
    assert len(miss["S36"]) == 2
    other = Q.uncounted_places(boxes, "S36", [], miss["S36"], pair_pt=pts.PAIR_PT)
    assert other == [], f"a phantom third place between two tags: {other}"


def test_a_mark_in_a_table_row_on_a_plan_sheet_is_not_a_place_to_ask_about():
    boxes = [("D36", 292, 197, 308, 203, "ltr")]
    from lib.plan_light_fixtures import _h_rules
    # a PROVEN schedule: ruled grid, TAG head in the first cell, a rule under each row, a vertical rule each side
    boxes = [("TAG", 292, 177, 308, 183, "ltr"), ("D36", 292, 197, 308, 203, "ltr"), ("D36", 292, 217, 308, 223, "ltr"),
             ("SIZE", 330, 177, 346, 183, "ltr"), ("3070", 330, 197, 346, 203, "ltr"), ("3070", 330, 217, 346, 223, "ltr")]
    ys = [170.0, 190.0, 210.0, 230.0]
    rules = _h_rules([_rule(y, 200.0, 420.0) for y in ys])
    verticals = [(x, 170.0, 230.0) for x in (260.0, 340.0)]
    # a table row on a plan sheet is a printed place like any other: it is offered to the person ("tag, or a table row?")
    assert len(Q.uncounted_places(boxes, "D36", [], [], rules=rules, verticals=verticals)) == 2
    # the same two words with nothing proving a table are places to ask about
    assert len(Q.uncounted_places([b for b in boxes if b[0] == "D36"], "D36", [], [], rules=rules[:2])) == 2


def test_a_group_never_asks_about_more_places_than_the_pass_printed():
    item = _health(3, "D36", 0, 2)
    live = {"read": [], "unseated": [(100.0, 100.0), (300.0, 100.0)], "other": [(500.0, 100.0)]}
    g = Q.build_group(PID, item, _page(3), FAMILY, live, now=NOW)
    assert g["status"] == Q.UNMATCHED, (g["status"], len(g["spots"]))


def test_a_count_is_never_confirmed_above_what_is_printed():
    g = Q.build_group(PID, _health(3, "D36", 0, 2), _page(3), FAMILY, _live(3, "D36", 0, 2), now=NOW)
    g["spots"].append(dict(g["spots"][0], id="phantom", x=1.0, y=1.0))
    for sp in g["spots"]:
        g = Q.answer_spot(g, sp["id"], "yes", user_id="u", name="n", role="pm", now=NOW)
    g = Q.answer_spot(g, Q.COMPLETE, "yes", user_id="u", name="n", role="pm", now=NOW)
    assert Q.confirmed_count(g) is None, "3 confirmed against 2 printed"


# ── P1-2 ────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_a_floor_complete_answer_does_not_overwrite_an_answer_saved_after_the_list_loaded():
    db = AsyncFakeDB()
    gs = H._many(2)
    for g in gs:
        g["sheet_number"] = gs[0]["sheet_number"]        # two marks on one floor: one floor question carries both
        g = Q.answer_spot(g, g["spots"][0]["id"], "yes", user_id="u0", name="Earlier", role="pm", now=NOW)
        db[Q.COLLECTION].docs.append(copy.deepcopy(g))
    ordered = Q.rank(db[Q.COLLECTION].docs, {}, batch=Q.BATCH_ASK_ONCE)
    cg = [q for q in Q.questions_for(ordered["ordered"], in_batch=ordered["batch"]) if q["kind"] == "complete" and q.get("members")]
    assert cg, "the fixture offers no group completeness question"
    d0 = db[Q.COLLECTION].docs[0]
    a = Q.answer_spot(d0, Q.COMPLETE, "no", user_id="uA", name="A", role="pm", now=NOW2)
    d0.update(completeness=a["completeness"], updated_at=a["updated_at"])
    r = H._post(db, [{"group_id": m["group_id"], "spot_id": m["spot_id"]} for m in cg[0]["members"]])
    assert r.status_code == 409, r.status_code
    d0 = next(d for d in db[Q.COLLECTION].docs if d["_id"] == gs[0]["_id"])
    assert d0["completeness"]["answer"] == "no" and d0["completeness"]["answered_by_name"] == "A"


# ── P1-3 ────────────────────────────────────────────────────────────────────────────────────────────────────────

def _sym(x, y):
    return {"x": x, "y": y, "box": (x - 10, y - 5, x + 10, y + 5), "shape": "rect"}


def _no_then_read():
    page = {"file_id": "f", "file_hash": "h", "page_number": 3, "sheet_title": "3RD FLOOR PLAN"}
    old = Q.build_group("p", _health(3, "D36", 1, 3), dict(page, sheet_number="A-103.00"), "DOOR",
                        {"read": [_sym(100, 100)], "unseated": [(300, 100), (500, 100)]}, now=NOW)
    for sp in old["spots"]:
        old = Q.answer_spot(old, sp["id"], "yes" if sp["x"] == 300 else "no", user_id="u", name="Maria", role="pm", now=NOW)
    new = Q.build_group("p", _health(3, "D36", 2, 3), dict(page, sheet_number="A-103.00"), "DOOR",
                        {"read": [_sym(100, 100), _sym(500, 100)], "unseated": [(300, 100)]}, now=NOW)
    return old, new


def test_a_persons_no_is_never_counted_when_a_later_reading_reads_that_place():
    old, new = _no_then_read()
    m = Q.refresh_group(old, new)
    assert Q.confirmed_count(m) is None, "the place a person rejected was counted"
    # the two disagree: the place is IN DISPUTE and asked again (never a dead end, never silently counted or dropped)
    assert m["status"] == Q.READY and len(Q.disputed_spots(m)) == 1, m.get("unmatched_reason")
    assert Q.provenance(m) == "", "claims a person confirmed something a person rejected"


def test_the_screen_says_where_the_app_reading_and_a_no_disagree():
    old, _new = _no_then_read()
    assert "answered no" in Q.read_by_app_sentence(old)


# ── P2-4 ────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_a_refusal_that_no_longer_parses_is_still_a_refusal_not_a_gone_one():
    g = _groups(only={(2, "D36")})[0]
    bad = dict(_health(2, "D36", 9, 14), detail="D36 on A-102.00 (filed set): not counted - the text layer prints it -1 more "
                                               "time(s) than a tag symbol was read for (9 tag symbol(s) read, None printed outside tables; x)")
    assert Q.refusal_items([bad]) == []
    assert Q.superseded_groups([g], [bad]) == [], "'the app now reads every one itself' for a tag that is still refused"
    assert Q.unparseable_refusals([bad]) == [bad]


def test_the_list_names_a_group_whose_refusal_stopped_parsing_and_does_not_call_it_read_by_the_app():
    gs = _groups()
    db, _ = _evidence(groups=gs)
    for h in db.plan_set_health.docs:
        if h.get("subject") == "D36" and h.get("sheet") == "A-102.00":
            h["detail"] = h["detail"].replace("9 tag symbol(s) read, 14 printed", "9 tag symbol(s) read, None printed")
    with patch.object(server, "db", db), patch.object(server, "_spot_blockers", _no_blockers):
        out = asyncio.run(server.list_spot_questions(PID, current_user=MARIA))
    assert not [r for r in out["summary"]["read_by_app"] if r["sheet"] == "A-102.00"]
    # its words cannot be read, so it can never be rebuilt: it is not asked (nobody answers into a count nothing applies),
    # and the refusal is named - never "the app reads it"
    assert not [q for q in out["questions"] if q["tag"] == "D36" and q["sheet"] == "A-102.00"]
    assert any(n["sheet"] == "A-102.00" and n["tag"] == "D36" for n in out["summary"]["not_asked"])


# ── P2-5 ────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_a_tag_over_tile_lines_refused_by_the_pass_is_an_askable_place():
    boxes = [("S36", 92, 97, 108, 103, "ltr"), ("S36", 292, 197, 308, 203, "ltr")]
    page = _page_of_words(boxes, [_rule(195.0), _rule(205.0)])
    syms = [{"text": "S36", "x": 100.0, "y": 100.0, "box": (90, 90, 110, 110), "shape": "rect", "table": False},
            {"text": "S36", "x": 300.0, "y": 200.0, "box": (290, 195, 310, 205), "shape": "rect", "table": True}]
    with patch("lib.plan_page.open_page", lambda *a, **k: page), \
            patch.object(pts, "tag_symbols", lambda pg, **k: {"symbols": syms, "why": None}):
        out = server._spot_read_page("x.pdf", 1, ["S36"], None)
    live = out["S36"]
    item = _health(3, "S36", 1, 2)
    g = Q.build_group(PID, item, _page(3), FAMILY, live, now=NOW)
    assert g["status"] == Q.READY and len(g["spots"]) == 1, (g["status"], g.get("unmatched_reason"))


def test_a_refusal_no_group_can_match_says_plainly_why():
    g = Q.build_group(PID, _health(3, "S36", 3, 4), _page(3), FAMILY, {"read": [_sym(1, 1), _sym(2, 2), _sym(3, 3)], "unseated": []}, now=NOW)
    assert g["status"] == Q.UNMATCHED and g.get("unmatched_reason")


# ── P2-6 ────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_an_unmatched_group_is_read_again_when_the_refusal_moves():
    gs = _groups()
    old = next(x for x in gs if x["tag"] == "D36" and x["sheet_number"] == "A-102.00")
    bad = Q.build_group(PID, _health(2, "D36", 9, 14), _page(2), FAMILY, {"read": [], "unseated": []}, now=NOW)
    assert bad["status"] == Q.UNMATCHED and bad["_id"] == old["_id"]
    gs = [bad if x["_id"] == old["_id"] else x for x in gs]
    db, _ = _evidence(groups=gs)
    for h in db.plan_set_health.docs:
        if h.get("subject") == "D36" and h.get("sheet") == "A-102.00":
            h["detail"] = _health(2, "D36", 12, 14)["detail"]
    R._prepare(db, _live(2, "D36", 12, 14), _page(2))
    doc = next(d for d in db["plan_spot_questions"].docs if d["_id"] == old["_id"])
    assert doc["status"] == Q.READY and len(doc["spots"]) == 2, (doc["status"], doc.get("unmatched_reason"))


# ── P2-7 ────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_a_reuploaded_drawing_retires_the_groups_made_from_the_old_one():
    gs = _groups()
    old = next(x for x in gs if x["tag"] == "D36" and x["sheet_number"] == "A-102.00")
    db, _ = _evidence(groups=gs, index_hash="NEW" + "0" * 29)      # the job holds the new file
    new_page = _page(2, hash_="NEW" + "0" * 29)
    R._prepare(db, _live(2, "D36", 9, 14), new_page)
    doc = next(d for d in db["plan_spot_questions"].docs if d["_id"] == old["_id"])
    assert doc["status"] == Q.VOID, doc["status"]
    assert any(d["page_hash"] == Q.page_hash(new_page["file_hash"], new_page["page_number"])
               for d in db["plan_spot_questions"].docs if d.get("page_hash")), "no group for the new drawing"


def test_the_list_never_shows_a_group_made_from_another_version_of_the_page():
    gs = _groups()
    db, _ = _evidence(groups=gs, index_hash="NEW" + "0" * 29)

    async def pages(_pid, **_how):
        return [("filed", [dict(d) for d in db.document_page_index.docs])], {}
    with patch.object(server, "db", db), patch.object(server, "_spot_blockers", _no_blockers), \
            patch.object(server, "_glyph_pages", pages):
        out = asyncio.run(server.list_spot_questions(PID, current_user=MARIA))
    assert out["questions"] == [], "questions from the old drawing are still listed"


def test_no_picture_is_cut_from_a_drawing_the_group_was_not_built_from():
    gs = _groups()
    g = next(x for x in gs if x["tag"] == "D36" and x["sheet_number"] == "A-102.00")
    db, _ = _evidence(groups=gs)
    newp = _page(2, hash_="NEW" + "0" * 29)

    async def items(_pid):
        return [], {("filed", newp["sheet_number"]): newp}, {"f-ar": {"r2_key": "k"}}

    async def pdf(*a, **k):
        raise AssertionError("the new file was opened for an old group")
    with patch.object(server, "db", db), patch.object(server, "_spot_current_items", items), patch.object(server, "_spot_pdf", pdf):
        with pytest.raises(HTTPException) as e:
            asyncio.run(server.spot_question_crop(PID, g["_id"], g["spots"][0]["id"], current_user=MARIA))
    assert e.value.status_code == 409
