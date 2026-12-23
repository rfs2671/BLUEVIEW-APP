"""A re-read that improves a refusal (D36 on A-102: 9 of 14 -> 12 of 14) is STILL a refusal: its group stays asked and is
refreshed against the new numbers, with the answers already given kept (Codex review of #1136). Only a refusal that is
GONE hides the group. Synthetic fixtures only."""
import asyncio
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_a_person_confirms_what_the_drawing_read_cannot_settle import (  # noqa: E402
    PID, FAMILY, NOW, MARIA, _evidence, _groups, _health, _live, _page, _no_blockers, _noop)
import server  # noqa: E402
from lib import plan_sheet_check as sc  # noqa: E402
from lib import plan_spot_questions as Q  # noqa: E402


def _improved():
    gs = _groups()
    db, _ = _evidence(groups=gs)
    for h in db.plan_set_health.docs:
        if h.get("subject") == "D36" and h.get("sheet") == "A-102.00":
            h["detail"] = _health(2, "D36", 12, 14)["detail"]
    return gs, db


def test_a_refusal_that_changed_its_numbers_is_still_asked():
    gs, db = _improved()
    with patch.object(server, "db", db), patch.object(server, "_spot_blockers", _no_blockers), \
            patch.object(sc, "MAX_QUESTIONS", 99):          # hidden or asked, apart from the cap of three
        out = asyncio.run(server.list_spot_questions(PID, current_user=MARIA))
    assert [q for q in out["questions"] if q["tag"] == "D36" and q["sheet"] == "A-102.00"], "the group was hidden"
    assert not [r for r in out["summary"].get("read_by_app", []) if r["sheet"] == "A-102.00"], \
        "the screen says the app reads every tag itself"


def test_a_refusal_that_is_gone_still_hides_the_group():
    gs, db = _improved()
    db.plan_set_health.docs[:] = [h for h in db.plan_set_health.docs
                                  if not (h.get("subject") == "D36" and h.get("sheet") == "A-102.00")]
    with patch.object(server, "db", db), patch.object(server, "_spot_blockers", _no_blockers):
        out = asyncio.run(server.list_spot_questions(PID, current_user=MARIA))
    assert not [q for q in out["questions"] if q["tag"] == "D36" and q["sheet"] == "A-102.00"]


def test_prepare_refreshes_a_ready_group_whose_refusal_changed_and_keeps_its_answers():
    gs, db = _improved()
    g = next(x for x in gs if x["tag"] == "D36" and x["sheet_number"] == "A-102.00")
    first = g["spots"][0]["id"]
    g = Q.answer_spot(g, first, "yes", user_id="u", name="Roy", role="admin", now=NOW)
    gs = [g if x["_id"] == g["_id"] else x for x in gs]
    db, _ = _evidence(groups=gs)
    for h in db.plan_set_health.docs:
        if h.get("subject") == "D36" and h.get("sheet") == "A-102.00":
            h["detail"] = _health(2, "D36", 12, 14)["detail"]
    page = _page(2)

    async def items(_pid):
        its = Q.refusal_items([dict(h) for h in db.plan_set_health.docs])
        return its, {("filed", page["sheet_number"]): page}, {}

    async def noargs(*a, **k):
        return None

    async def health(_pid):
        return [dict(h) for h in db.plan_set_health.docs]

    async def pids(_pid):
        return []

    async def scheds(*a, **k):
        return [{"name": FAMILY, "columns": [], "rows": [], "tier": "text_layer", "sheet_number": "A-402.00",
                 "form": "panels_text", "marks": ["D36", "F1", "G2"], "qty": {}, "shapes": {}}]
    live = _live(2, "D36", 12, 14)
    with patch.object(server, "db", db), patch.object(server, "_spot_current_items", items), \
            patch.object(server, "_glyph_page_ids", pids), patch.object(server, "_opening_schedules_for_questions", scheds), \
            patch.object(server, "_project_company_id", lambda p: _co()), patch.object(server, "_spot_health_docs", health), \
            patch.object(server, "_spot_pdf", noargs), patch.object(server, "_spot_read_page", lambda *a, **k: {"D36": live}):
        asyncio.run(server._spot_prepare(PID))
    doc = next(d for d in db["plan_spot_questions"].docs if d["_id"] == g["_id"])
    assert doc["refusal_detail"] == _health(2, "D36", 12, 14)["detail"]
    assert len(doc["spots"]) == 2, [s["id"] for s in doc["spots"]]
    assert doc["printed_n"] == 14 and doc["symbols_read_n"] == 12
    kept = [x for x in doc["spots"] + doc.get("earlier_spots", []) if x.get("answer") == "yes"]
    assert [x["id"] for x in kept] == [first], "the answer already given was lost"


async def _co():
    return "c1"


def test_an_answer_saved_while_the_refresh_reads_the_page_is_not_erased():
    gs, db = _improved()
    g = next(x for x in gs if x["tag"] == "D36" and x["sheet_number"] == "A-102.00")
    page = _page(2)
    live = _live(2, "D36", 12, 14)
    mid = g["spots"][-1]["id"]          # a place the new read still asks about is answered DURING the read

    async def items(_pid):
        return Q.refusal_items([dict(h) for h in db.plan_set_health.docs]), {("filed", page["sheet_number"]): page}, {}

    async def noargs(*a, **k):
        return None

    async def health(_pid):
        return [dict(h) for h in db.plan_set_health.docs]

    async def pids(_pid):
        return []

    async def scheds(*a, **k):
        return [{"name": FAMILY, "columns": [], "rows": [], "tier": "text_layer", "sheet_number": "A-402.00",
                 "form": "panels_text", "marks": ["D36", "F1", "G2"], "qty": {}, "shapes": {}}]

    def read_while_someone_answers(*a, **k):
        d = next(x for x in db["plan_spot_questions"].docs if x["_id"] == g["_id"])
        new = Q.answer_spot(d, mid, "yes", user_id="u", name="Roy", role="admin", now=NOW)
        d["spots"], d["updated_at"] = new["spots"], "saved-during-the-read"
        return {"D36": live}
    with patch.object(server, "db", db), patch.object(server, "_spot_current_items", items), \
            patch.object(server, "_glyph_page_ids", pids), patch.object(server, "_opening_schedules_for_questions", scheds), \
            patch.object(server, "_project_company_id", lambda p: _co()), patch.object(server, "_spot_health_docs", health), \
            patch.object(server, "_spot_pdf", noargs), patch.object(server, "_spot_read_page", read_while_someone_answers):
        asyncio.run(server._spot_prepare(PID))
    doc = next(d for d in db["plan_spot_questions"].docs if d["_id"] == g["_id"])
    kept = [x for x in doc["spots"] + doc.get("earlier_spots", []) if x.get("answer") == "yes"]
    assert [x["id"] for x in kept] == [mid], "the answer saved during the read was erased"
    assert doc["refusal_detail"] == _health(2, "D36", 12, 14)["detail"]


def test_a_failed_read_leaves_the_old_group_asked_and_retryable():
    gs, db = _improved()
    g = next(x for x in gs if x["tag"] == "D36" and x["sheet_number"] == "A-102.00")
    page = _page(2)

    async def items(_pid):
        return Q.refusal_items([dict(h) for h in db.plan_set_health.docs]), {("filed", page["sheet_number"]): page}, {}

    async def health(_pid):
        return [dict(h) for h in db.plan_set_health.docs]

    async def pids(_pid):
        return []

    async def scheds(*a, **k):
        return [{"name": FAMILY, "columns": [], "rows": [], "tier": "text_layer", "sheet_number": "A-402.00",
                 "form": "panels_text", "marks": ["D36", "F1", "G2"], "qty": {}, "shapes": {}}]

    async def broken_pdf(*a, **k):
        raise OSError("the file store did not answer")
    with patch.object(server, "db", db), patch.object(server, "_spot_current_items", items), \
            patch.object(server, "_glyph_page_ids", pids), patch.object(server, "_opening_schedules_for_questions", scheds), \
            patch.object(server, "_project_company_id", lambda p: _co()), patch.object(server, "_spot_health_docs", health), \
            patch.object(server, "_spot_pdf", broken_pdf):
        asyncio.run(server._spot_prepare(PID))
    doc = next(d for d in db["plan_spot_questions"].docs if d["_id"] == g["_id"])
    assert doc["status"] == Q.READY and len(doc["spots"]) == len(g["spots"]), (doc["status"], len(doc["spots"]))
    assert doc["refusal_detail"] == g["refusal_detail"], "the old group was replaced by a failed refresh"


def _prepare(db, live, page):
    async def items(_pid):
        return Q.refusal_items([dict(h) for h in db.plan_set_health.docs]), {("filed", page["sheet_number"]): page}, {}

    async def noargs(*a, **k):
        return None

    async def health(_pid):
        return [dict(h) for h in db.plan_set_health.docs]

    async def pids(_pid):
        return []

    async def scheds(*a, **k):
        return [{"name": FAMILY, "columns": [], "rows": [], "tier": "text_layer", "sheet_number": "A-402.00",
                 "form": "panels_text", "marks": ["D36", "F1", "G2"], "qty": {}, "shapes": {}}]
    with patch.object(server, "db", db), patch.object(server, "_spot_current_items", items), \
            patch.object(server, "_glyph_page_ids", pids), patch.object(server, "_opening_schedules_for_questions", scheds), \
            patch.object(server, "_project_company_id", lambda p: _co()), patch.object(server, "_spot_health_docs", health), \
            patch.object(server, "_spot_pdf", noargs), patch.object(server, "_spot_read_page", lambda *a, **k: {"D36": live}):
        asyncio.run(server._spot_prepare(PID))


def test_a_full_prepare_over_a_pre_upgrade_group_whose_refusal_changed_leaves_every_spot_whole():
    gs = _groups()
    old = next(x for x in gs if x["tag"] == "D36" and x["sheet_number"] == "A-102.00")
    old = dict(old, spots=[{k: v for k, v in sp.items() if k != "look"} for sp in old["spots"]])   # made before looks existed
    assert len(old["spots"]) == 5
    gs = [old if x["_id"] == old["_id"] else x for x in gs]
    db, _ = _evidence(groups=gs)
    for h in db.plan_set_health.docs:
        if h.get("subject") == "D36" and h.get("sheet") == "A-102.00":
            h["detail"] = _health(2, "D36", 12, 14)["detail"]
    live = _live(2, "D36", 12, 14)
    look = ["a-look"]
    live["looks"] = [(x, y, look) for x, y in live["unseated"]]
    _prepare(db, live, _page(2))
    doc = next(d for d in db["plan_spot_questions"].docs if d["_id"] == old["_id"])
    assert len(doc["spots"]) == 2, len(doc["spots"])
    for sp in doc["spots"]:
        assert all(k in sp for k in ("id", "x", "y")), f"a spot without its place: {sp}"
        assert sp.get("look") == look, "the refreshed spot lost its look"


def test_the_backfill_writes_only_to_the_group_as_it_is_now():
    gs = _groups()
    old = next(x for x in gs if x["tag"] == "D36" and x["sheet_number"] == "A-103.00")
    old = dict(old, spots=[{k: v for k, v in sp.items() if k != "look"} for sp in old["spots"]])
    gs = [old if x["_id"] == old["_id"] else x for x in gs]
    db, _ = _evidence(groups=gs)
    live = _live(3, "D36", 8, 14)
    live["looks"] = [(x, y, ["b-look"]) for x, y in live["unseated"]]
    _prepare(db, live, _page(3))
    doc = next(d for d in db["plan_spot_questions"].docs if d["_id"] == old["_id"])
    assert len(doc["spots"]) == len(old["spots"])
    assert all(sp.get("look") == ["b-look"] and all(k in sp for k in ("id", "x", "y")) for sp in doc["spots"])
