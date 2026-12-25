"""A PERSON CONFIRMS WHAT THE DRAWING READ CANNOT SETTLE (operator, 2026-12-17).

    "why for any uncertainty wont ask to have clear confident answers for human
    in the loop? few questions that really cant get by himself...."

Baily 3846: D36 on the 2nd floor prints 14 times and 9 tag symbols were read;
G2 on floors 3 and 4 prints 4 times and 0 symbols were read; F1 on the 3rd is
15 of 16. The app knows WHERE the printed tag text is and could not read a tag
symbol round it. It asks a person, one picture and one yes/no each, and the
answer becomes a count with its provenance - never the app's own reading.

What this holds (each is SHOWN failing on main, where none of it exists):

  questions    only refusals a person can settle by looking; ranked by what the
               answers finish; a batch of about ten; a live read that does not
               reproduce the pass's numbers asks nothing
  provenance   "counted by <name>, <role>, <date>: confirmed by a person from
               the drawing" - on the takeoff line, the plain page, the xlsx,
               the chat's evidence; "not sure" leaves the count refused
  per page     an answer is kept for the same file hash and voided by a changed
  hash         one; a changed refusal voids it too
  building     a whole-building total is a figure only when EVERY floor is
  total        counted (by the app or by a person) - and says which
  access       admin and PM/SM only: never a super, never a CP
Synthetic fixtures only: the repo is public, no drawing crop is committed.
"""
from __future__ import annotations

import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import spot_post
import asyncio
import io
import os
import re
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

from bson import ObjectId  # noqa: E402

import server  # noqa: E402
from async_fake_mongo import AsyncFakeDB  # noqa: E402
from lib import plan_emit as E  # noqa: E402
from lib import plan_search as S  # noqa: E402
from lib import plan_takeoff_export as TX  # noqa: E402

PID, CID = "p1", "c1"
FAMILY = "DOOR SCHEDULE"
TAGS = ["D36", "F1", "G2"]
NOW = datetime(2026, 12, 17, 15, 0, tzinfo=timezone.utc)
MARIA = {"id": "u-maria", "full_name": "Maria Lopez", "role": "pm", "company_id": CID}
FILE_HASH = "7c93d9081fb7363dc9aaa677f666af13"

#: floor: (sheet, title, page number, page id)
FLOORS = {
    1: ("A-101.00", "PROPOSED 1ST FLOOR PLAN", 14),
    2: ("A-102.00", "PROPOSED 2ND FLOOR PLAN", 15),
    3: ("A-103.00", "PROPOSED 3RD FLOOR PLAN", 16),
    4: ("A-104.00", "PROPOSED 4TH FLOOR PLAN", 17),
}
OIDS = {k: str(ObjectId()) for k in FLOORS}


def _present():
    assert importlib_find("lib.plan_spot_questions"), "no lib.plan_spot_questions: nobody is asked in this tree"
    assert hasattr(server, "answer_spot_question"), "no answer route for a spot question in this tree"


def importlib_find(name):
    import importlib.util
    return importlib.util.find_spec(name) is not None


def _page(level, hash_=FILE_HASH):
    sheet, title, n = FLOORS[level]
    return {"project_id": PID, "company_id": CID, "file_id": "f-ar", "file_hash": hash_,
            "file_name": "AR.pdf", "page_id": OIDS[level], "page_number": n,
            "sheet_number": sheet, "sheet_title": title, "discipline": "AR",
            "drawing_track": "filed", "drawing_track_label": None}


def _rows(level, counts):
    """The pass's own rows of one floor: `counts` {tag: n} read from tag symbols."""
    page = _page(level)
    recs = [{"tag": t, "unit": None, "glyph_status": "resolved", "placement": "refused",
             "reason": "refused: no membership map", "label_text": t, "label_box": (1, 2, 3, 4),
             "symbol_bbox": (5, 6, 7, 8), "symbol_at": (6, 7), "at_arch": None, "label_at": (2, 3),
             "count_confirmed": True, "count_basis": "tag_symbol"}
            for t, n in counts.items() for _ in range(n)]
    rows = E.glyph_rows({"records": recs, "method": "sheet_scope", "fallback_reason": None,
                         "registration": {"dx": 0.0, "dy": 0.0, "usable": True}},
                        mech=page, arch=page, family=FAMILY, pass_key=f"{page['sheet_number']}|openings|{FAMILY}",
                        units={"tags": [], "method": "sheet_scope", "zero_units": False, "multi_level": {}},
                        widest_door={"inches": 40.0}, mech_count=len(recs))
    for r in rows:
        r["payload"].update(kind="opening", track="filed", opening_version=2)
    return rows


def _health(level, tag, read, printed):
    sheet = FLOORS[level][0]
    return {"kind": "tag_count_refused", "sheet": sheet, "subject": tag, "track": "filed",
            "detail": f"{tag} on {sheet} (filed set): not counted - the text layer prints it "
                      f"{printed - read} more time(s) than a tag symbol was read for ({read} tag "
                      f"symbol(s) read, {printed} printed outside tables; a tag under a dimension, under "
                      f"another symbol, or in a shape not read); a short count is not shown as confirmed"}


#: Baily's refusals: (floor, tag, read, printed)
REFUSED = [(2, "D36", 9, 14), (3, "D36", 8, 14), (3, "F1", 15, 16), (3, "G2", 0, 4),
           (4, "D36", 8, 14), (4, "G2", 0, 4)]


def _world_rows(a105=False):
    """What the pass stored: A-101 counted whole (D36 1, G2 1, F1 2); A-102 F1 16;
    the refused (floor, tag) pairs have NO rows (the pass drops a short tag);
    A-104 F1 16. `a105`: the typical sheet no one has read."""
    rows = _rows(1, {"D36": 1, "G2": 1, "F1": 2}) + _rows(2, {"F1": 16}) + _rows(4, {"F1": 16})
    if a105:
        page = {"project_id": PID, "company_id": CID, "file_id": "f-ar", "file_hash": FILE_HASH,
                "file_name": "AR.pdf", "page_id": str(ObjectId()), "page_number": 18,
                "sheet_number": "A-105.00", "sheet_title": "PROPOSED 5TH, 6TH, 7TH FLOOR PLAN"}
        r = E.sheet_refusal(page, "doors and windows not read: A-105.00 names 3 levels (5, 6, 7) and its "
                                  "drawings are not separated with proof", pass_key="openings|A-105.00",
                            role="opening")
        r["payload"].update(kind="opening", track="filed")
        rows.append(r)
    for i, r in enumerate(rows):
        r["ordinal"] = i
    return rows


def _live(level, tag, read, printed):
    """What a new read of the page finds: `read` symbols, `printed - read` unseated places."""
    return {"read": [{"x": 100.0 + 40 * i, "y": 50.0 + 10 * level, "box": (90 + 40 * i, 40, 110 + 40 * i, 60),
                      "shape": "rect", "text": tag} for i in range(read)],
            "unseated": [(900.0 + 120 * i, 300.0 + 10 * level) for i in range(printed - read)]}


def _groups(only=None):
    from lib import plan_spot_questions as Q
    out = []
    for lv, tag, read, printed in REFUSED:
        if only and (lv, tag) not in only:
            continue
        item = _health(lv, tag, read, printed)
        out.append(Q.build_group(PID, item, _page(lv), FAMILY, _live(lv, tag, read, printed),
                                 now=NOW, company_id=CID))
    return out


COMPLETE = "complete"     # the id of the last question of a group: "is every tag on this floor boxed?"


def _answer_all(group, answers, user=MARIA, when=NOW, complete="yes"):
    """Answer each spot, then (when every spot is yes or no) the completeness question."""
    from lib import plan_spot_questions as Q
    g = group
    for s, a in zip(group["spots"], answers):
        g = Q.answer_spot(g, s["id"], a, user_id=user["id"], name=user["full_name"],
                          role=user["role"], now=when)
    if complete and all(a in ("yes", "no") for a in answers) and len(answers) == len(group["spots"]):
        g = Q.answer_spot(g, COMPLETE, complete, user_id=user["id"], name=user["full_name"],
                          role=user["role"], now=when) or g
    return g


TYPICAL_PAGE_ID = str(ObjectId())
TYPICAL = ("A-105.00", "PROPOSED 5TH, 6TH, 7TH FLOOR PLAN", 18)


def _typical_page():
    return {"project_id": PID, "company_id": CID, "file_id": "f-ar", "file_hash": FILE_HASH,
            "file_name": "AR.pdf", "page_id": TYPICAL_PAGE_ID, "page_number": TYPICAL[2],
            "sheet_number": TYPICAL[0], "sheet_title": TYPICAL[1], "discipline": "AR",
            "drawing_track": "filed", "drawing_track_label": None}


def _typical_rows():
    """The pass's rows on the typical sheet: F1 read twice, each row saying it is counted for floors 5, 6, 7."""
    page = _typical_page()
    recs = [{"tag": "F1", "unit": None, "glyph_status": "resolved", "placement": "refused",
             "reason": "refused: no membership map", "label_text": "F1", "label_box": (1, 2, 3, 4),
             "symbol_bbox": (5, 6, 7, 8), "symbol_at": (6, 7), "at_arch": None, "label_at": (2, 3),
             "count_confirmed": True, "count_basis": "tag_symbol"} for _ in range(2)]
    rows = E.glyph_rows({"records": recs, "method": "sheet_scope", "fallback_reason": None,
                         "registration": {"dx": 0.0, "dy": 0.0, "usable": True}},
                        mech=page, arch=page, family=FAMILY, pass_key="A-105.00|openings|" + FAMILY,
                        units={"tags": [], "method": "sheet_scope", "zero_units": False, "multi_level": {}},
                        widest_door={"inches": 40.0}, mech_count=len(recs))
    for r in rows:
        r["payload"].update(kind="opening", track="filed", opening_version=2, typical_levels=["5", "6", "7"])
    return rows


def _typical_health():
    return [dict(_health_sheet(TYPICAL[0], "D36", 9, 14)),
            {"kind": "typical_floor_sheet", "sheet": TYPICAL[0], "subject": TYPICAL[0], "track": "filed",
             "detail": "A-105.00 (PROPOSED 5TH, 6TH, 7TH FLOOR PLAN) is one drawing titled for floors 5, 6, 7: "
                       "typical floor - drawn once, counted for each of those floors. Its door and window tags, "
                       "printed room areas and stairs are read once and counted for each of those floors; a "
                       "building total counts them once per floor"}]


def _health_sheet(sheet, tag, read, printed):
    h = _health(2, tag, read, printed)
    h["sheet"] = sheet
    h["detail"] = h["detail"].replace("A-102.00", sheet)
    return h


def _evidence(groups=(), a105=False, index_hash=FILE_HASH, health=None, typical=False):
    db = AsyncFakeDB()
    rows = _world_rows(a105)
    # the drawing itself: a page whose file is gone is a deleted drawing, and nothing read from it is kept (server._pages_lost)
    db.project_files.docs.append({"_id": "f-ar", "project_id": PID, "company_id": CID, "name": "AR.pdf", "is_deleted": False})
    if typical:
        rows = rows + _typical_rows()
        for i, r in enumerate(rows):
            r["ordinal"] = i
        db.document_page_index.docs.append({
            "_id": ObjectId(TYPICAL_PAGE_ID), "project_id": PID, "company_id": CID, "file_id": "f-ar",
            "file_hash": index_hash, "file_name": "AR.pdf", "page_number": TYPICAL[2],
            "sheet_number": TYPICAL[0], "sheet_title": TYPICAL[1], "discipline": "AR"})
        health = list(health or []) + _typical_health()
    for r in rows:
        db.plan_records.docs.append(dict(r, project_id=PID))
    for lv, tag, read, printed in REFUSED:
        db.plan_set_health.docs.append(dict(_health(lv, tag, read, printed), project_id=PID))
    for h in health or []:
        db.plan_set_health.docs.append(dict(h, project_id=PID))
    for lv, (sheet, title, n) in FLOORS.items():
        db.document_page_index.docs.append({
            "_id": ObjectId(OIDS[lv]), "project_id": PID, "company_id": CID, "file_id": "f-ar",
            "file_hash": index_hash, "file_name": "AR.pdf", "page_number": n, "sheet_number": sheet,
            "sheet_title": title, "discipline": "AR"})
    db["plan_opening_schedules"].docs.append({
        "project_id": PID, "name": FAMILY, "columns": [], "rows": [], "tier": "text_layer",
        "sheet_number": "A-402.00", "form": "panels_text", "marks": TAGS, "qty": {}, "shapes": {},
        "read_from": ["A-402.00"]})
    for g in groups:
        db["plan_spot_questions"].docs.append(dict(g))
    pages = sorted({r["page_id"] for r in rows} | set(OIDS.values()) | ({TYPICAL_PAGE_ID} if typical else set()))

    async def page_ids(_pid):
        return pages
    return db, page_ids


def _records(**kw):
    db, page_ids = _evidence(**kw)
    with patch.object(server, "db", db), patch.object(server, "_glyph_page_ids", page_ids):
        return asyncio.run(server._glyph_evidence(PID, "", everything=True))


def _dw(lines):
    return [ln for ln in lines if ln.trade == TX.DOORS_WINDOWS]


def _at_least(case, t, tag):
    """While a floor is open the building total is "at least" what is counted, never a bare number and never nothing."""
    b = _line(t.lines, tag, "Building")
    if b is not None:
        case.assertTrue(b.minimum, b)
        case.assertIn("waiting for an answer", b.check)


def _line(lines, tag, scope, level=""):
    got = [ln for ln in _dw(lines) if ln.tag.replace("Type ", "") == tag and ln.scope == scope
           and (not level or re.search(level, ln.level))]
    return got[0] if got else None


# ═══════════════════════════════════════════════════════════════════════════

class OnMainTheShortCountIsRefusedAndNothingAsksAPerson(unittest.TestCase):
    """The starting point, true on main and after: no answer, no change."""

    def test_the_short_floor_lines_are_refused_with_the_passes_reason(self):
        t = TX.build(_records(), [], {})
        ln = _line(t.refused, "D36", "Floor", "2ND")
        self.assertIsNotNone(ln)
        self.assertIn("9 tag symbol(s) read, 14 printed", ln.reason)
        self.assertIsNone(_line(t.lines, "D36", "Floor", "2ND"))
        _at_least(self, t, "D36")


class TheQuestionsAreOnlyWhatAPersonCanSettle(unittest.TestCase):

    def setUp(self):
        _present()
        from lib import plan_spot_questions as Q
        self.Q = Q

    def test_the_numbers_come_from_the_passes_own_words(self):
        self.assertEqual(self.Q.parse_numbers(_health(2, "D36", 9, 14)["detail"]), (9, 14))
        self.assertIsNone(self.Q.parse_numbers("nothing located"))
        self.assertEqual(len(self.Q.refusal_items([_health(2, "D36", 9, 14),
                                                   {"kind": "schedule_tag_not_proven", "sheet": "A-402.00",
                                                    "subject": "F4", "detail": "x"}])), 1)

    def test_a_live_read_that_matches_the_pass_makes_five_questions_for_d36_on_the_2nd(self):
        g = self.Q.build_group(PID, _health(2, "D36", 9, 14), _page(2), FAMILY, _live(2, "D36", 9, 14),
                               now=NOW, company_id=CID)
        self.assertEqual(g["status"], "ready")
        self.assertEqual(len(g["spots"]), 5)
        self.assertEqual(len(g["read_symbols"]), 9)
        self.assertEqual(self.Q.question_text(g)["question"], "Is this a D36 door?")

    def test_a_live_read_that_does_not_match_asks_nothing(self):
        bad = _live(2, "D36", 9, 14)
        bad["unseated"] = bad["unseated"][:4]            # 4 places where the pass refused on 5
        g = self.Q.build_group(PID, _health(2, "D36", 9, 14), _page(2), FAMILY, bad, now=NOW)
        self.assertEqual(g["status"], "unmatched")
        self.assertEqual(self.Q.rank([g])["batch"], [])
        bad2 = _live(2, "D36", 9, 14)
        bad2["read"] = bad2["read"][:8]                  # 8 symbols where the pass read 9
        self.assertEqual(self.Q.build_group(PID, _health(2, "D36", 9, 14), _page(2), FAMILY, bad2,
                                            now=NOW)["status"], "unmatched")

    def test_what_the_app_proved_is_never_asked(self):
        """A floor with no refusal has no group: groups come only from refusal items."""
        health = [_health(2, "D36", 9, 14)]
        self.assertEqual([h["subject"] for h in self.Q.refusal_items(health)], ["D36"])
        self.assertEqual(self.Q.refusal_items([{"kind": "openings_counted_from_tags", "sheet": "A-101.00",
                                                "subject": "A-101.00", "detail": "x"}]), [])

    def test_ranking_asks_the_cheapest_complete_first_and_a_batch_is_about_ten_spots(self):
        r = self.Q.rank(_groups(), blockers={})
        order = [(g["group"]["tag"], g["group"]["sheet_number"]) for g in r["ordered"]]
        self.assertEqual(order[0], ("F1", "A-103.00"), "one answer finishes F1's whole-building total")
        self.assertEqual(order[1][0], "G2", "G2 next")
        self.assertEqual([x[0] for x in order[-3:]], ["D36"] * 3)
        first = [g for g in r["ordered"] if g["group"]["_id"] in r["batch"]]
        # + the "is every tag boxed" of each floor where the app read a tag (with none read there is nothing to check)
        spots = sum(len(g["group"]["spots"]) + bool(g["group"]["read_symbols"]) for g in first)
        self.assertEqual(spots, r["batch_spots"])
        self.assertLessEqual(r["batch_spots"], 10 + 6)
        self.assertGreaterEqual(r["batch_spots"], 9)
        # never part of a floor: every group in the batch is whole
        for g in first:
            self.assertTrue(all(s["answer"] is None for s in g["group"]["spots"]))

    def test_a_blocked_building_total_is_not_promised(self):
        free = self.Q.rank(_groups(), blockers={})
        blocked = self.Q.rank(_groups(), blockers={("filed", "F1"): ["A-105.00 is not read"]})
        f1 = [g for g in blocked["ordered"] if g["group"]["tag"] == "F1"][0]
        self.assertFalse(f1["finishes_building"])
        self.assertEqual(f1["building_blocked_by"], ["A-105.00 is not read"])
        self.assertTrue([g for g in free["ordered"] if g["group"]["tag"] == "F1"][0]["finishes_building"])

    def test_not_sure_keeps_the_group_open_and_a_yes_no_group_is_complete(self):
        g = _groups({(2, "D36")})[0]
        unsure = _answer_all(g, ["yes", "yes", "no", "not_sure", "yes"])
        self.assertEqual(self.Q.state(unsure), "unsure")
        self.assertIsNone(self.Q.confirmed_count(unsure))
        done = _answer_all(g, ["yes", "yes", "no", "yes", "yes"])
        self.assertEqual(self.Q.state(done), "complete")
        self.assertEqual(self.Q.confirmed_count(done), 9 + 4)

    def test_an_answer_outside_yes_no_not_sure_is_refused(self):
        g = _groups({(2, "D36")})[0]
        self.assertIsNone(self.Q.answer_spot(g, g["spots"][0]["id"], "maybe", user_id="u", name="n",
                                             role="pm", now=NOW))
        self.assertIsNone(self.Q.answer_spot(g, "nope", "yes", user_id="u", name="n", role="pm", now=NOW))

    def test_the_provenance_sentence(self):
        g = _answer_all(_groups({(2, "D36")})[0], ["yes"] * 5)
        self.assertEqual(self.Q.provenance(g),
                         "counted by Maria Lopez, Project Manager, 17 Dec 2026: "
                         "confirmed by a person from the drawing")


class AnAnsweredFloorIsAFigureWithItsProvenance(unittest.TestCase):

    def setUp(self):
        _present()
        self.maria = lambda gs: gs
        self.d36_2 = _answer_all(_groups({(2, "D36")})[0], ["yes", "yes", "no", "yes", "yes"])

    def _build(self, groups, **kw):
        return TX.build(_records(groups=groups, **kw), [], {})

    def test_the_floor_becomes_a_figure_and_says_a_person_counted_it(self):
        t = self._build([self.d36_2])
        ln = _line(t.lines, "D36", "Floor", "2ND")
        self.assertIsNotNone(ln, "the person-confirmed floor is a verified line")
        self.assertEqual(ln.qty, 13)
        self.assertIn("counted by Maria Lopez, Project Manager, 17 Dec 2026: confirmed by a person "
                      "from the drawing", ln.check)
        self.assertIsNone(_line(t.refused, "D36", "Floor", "2ND"), "no longer refused")
        # the other floors stay refused: nobody has answered them
        self.assertIsNotNone(_line(t.refused, "D36", "Floor", "A-103|3RD"))
        _at_least(self, t, "D36")

    def test_not_sure_leaves_the_floor_refused(self):
        g = _answer_all(_groups({(2, "D36")})[0], ["yes", "yes", "no", "not_sure", "yes"])
        t = self._build([g])
        self.assertIsNone(_line(t.lines, "D36", "Floor", "2ND"))
        self.assertIsNotNone(_line(t.refused, "D36", "Floor", "2ND"))

    def test_four_of_five_answered_is_still_refused(self):
        g = _groups({(2, "D36")})[0]
        from lib import plan_spot_questions as Q
        for s, a in list(zip(g["spots"], ["yes", "yes", "yes", "yes"])):
            g = Q.answer_spot(g, s["id"], a, user_id="u", name="n", role="pm", now=NOW)
        t = self._build([g])
        self.assertIsNone(_line(t.lines, "D36", "Floor", "2ND"))

    def test_a_changed_drawing_voids_the_answers(self):
        t = self._build([self.d36_2], index_hash="0" * 32)
        self.assertIsNone(_line(t.lines, "D36", "Floor", "2ND"))
        self.assertIsNotNone(_line(t.refused, "D36", "Floor", "2ND"))

    def test_an_unchanged_drawing_keeps_them_across_a_re_read(self):
        """The group's id is its page hash; a re-read of the same file is the same hash."""
        from lib import plan_spot_questions as Q
        again = Q.build_group(PID, _health(2, "D36", 9, 14), _page(2), FAMILY, _live(2, "D36", 9, 14), now=NOW)
        self.assertEqual(again["_id"], self.d36_2["_id"])
        changed = Q.build_group(PID, _health(2, "D36", 9, 14), _page(2, hash_="f" * 32), FAMILY,
                                _live(2, "D36", 9, 14), now=NOW)
        self.assertNotEqual(changed["_id"], self.d36_2["_id"])
        self.assertNotEqual(changed["page_hash"], self.d36_2["page_hash"])

    def test_a_refusal_the_pass_now_words_differently_voids_the_answer(self):
        db, page_ids = _evidence(groups=[self.d36_2])
        for h in db.plan_set_health.docs:
            if h["sheet"] == "A-102.00" and h["subject"] == "D36":
                h["detail"] = h["detail"].replace("9 tag symbol(s) read, 14", "9 tag symbol(s) read, 15")
        with patch.object(server, "db", db), patch.object(server, "_glyph_page_ids", page_ids):
            t = TX.build(asyncio.run(server._glyph_evidence(PID, "", everything=True)), [], {})
        self.assertIsNone(_line(t.lines, "D36", "Floor", "2ND"))

    def test_a_voided_group_is_never_applied(self):
        g = dict(self.d36_2, status="void")
        self.assertIsNone(_line(self._build([g]).lines, "D36", "Floor", "2ND"))

    def test_the_chat_evidence_cites_the_person(self):
        text = S.render_opening_evidence(_records(groups=[self.d36_2]))
        self.assertIn("confirmed by a person from the drawing", text)
        self.assertIn("Maria Lopez", text)

    def test_the_gate_binds_the_figure_and_nothing_else_moves(self):
        rec = _records(groups=[self.d36_2])
        ok, bad = S.answer_is_grounded("The 2nd floor has 13 D36 doors.", rec, intent="count")
        self.assertTrue(ok, bad)
        ok, bad = S.answer_is_grounded("The 2nd floor has 14 D36 doors.", rec, intent="count")
        self.assertFalse(ok)
        # a floor nobody answered still binds nothing
        ok, bad = S.answer_is_grounded("The 3rd floor has 14 D36 doors.", rec, intent="count")
        self.assertFalse(ok)

    def test_the_plain_page_and_the_workbook_say_so_on_the_line(self):
        from lib import plan_takeoff_plain as PL
        t = self._build([self.d36_2])
        plain = PL.plain(t, t.height)
        mine = [r for r in plain.rows if "D36" in r.what or "Type D36" in r.what]
        self.assertTrue(any("confirmed by a person from the drawing" in (r.caveat or "") for r in mine), mine)
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(TX.write(t, project_name="x", generated="2026-12-17")))
        cells = " ".join(str(c.value) for ws in wb for row in ws.iter_rows() for c in row if c.value)
        self.assertIn("confirmed by a person from the drawing", cells)


class AWholeBuildingTotalNeedsEveryFloorAndSaysWhich(unittest.TestCase):

    def setUp(self):
        _present()
        spots = {"D36": {2: ["yes"] * 5, 3: ["yes"] * 4 + ["no"] * 2, 4: ["yes", "no", "yes", "yes", "yes", "yes"]},
                 "G2": {3: ["yes"] * 4, 4: ["yes", "yes", "no", "yes"]},
                 "F1": {3: ["yes"]}}
        by = {(lv, t): g for g in _groups() for lv, t in [(int(g["sheet_number"][4:5]) - 0, g["tag"])]}
        self.done = []
        for lv, tag, *_ in REFUSED:
            g = next(x for x in _groups() if x["tag"] == tag and x["sheet_number"] == FLOORS[lv][0])
            self.done.append(_answer_all(g, spots[tag][lv]))

    def test_every_floor_counted_gives_a_building_total_and_names_who_counted(self):
        t = TX.build(_records(groups=self.done), [], {})
        b = _line(t.lines, "D36", "Building")
        self.assertIsNotNone(b, [ln.reason for ln in _dw(t.refused) if ln.tag.endswith("D36")])
        # A-101 1 (app) + 2nd 9+5 + 3rd 8+4 + 4th 8+5
        self.assertEqual(b.qty, 1 + 14 + 12 + 13)
        self.assertIn("confirmed by a person from the drawing", b.check)
        self.assertIn("2nd", b.check)
        self.assertIn("read by the app", b.check, "says which part the app read")
        g2 = _line(t.lines, "G2", "Building")
        self.assertEqual(g2.qty, 1 + 4 + 3)
        f1 = _line(t.lines, "F1", "Building")
        self.assertEqual(f1.qty, 2 + 16 + 16 + 16)

    def test_one_floor_unanswered_keeps_the_building_total_refused(self):
        part = [g for g in self.done if not (g["tag"] == "D36" and g["sheet_number"] == "A-104.00")]
        t = TX.build(_records(groups=part), [], {})
        _at_least(self, t, "D36")
        self.assertIsNotNone(_line(t.lines, "D36", "Floor", "2ND"))
        self.assertIsNotNone(_line(t.refused, "D36", "Floor", "A-104|4TH"))

    def test_a_floor_answered_not_sure_keeps_it_refused(self):
        part = list(self.done)
        i = next(k for k, g in enumerate(part) if g["tag"] == "G2" and g["sheet_number"] == "A-104.00")
        part[i] = _answer_all(_groups({(4, "G2")})[0], ["yes", "yes", "not_sure", "yes"])
        t = TX.build(_records(groups=part), [], {})
        _at_least(self, t, "G2")

    def test_a_sheet_nobody_has_read_still_blocks_the_building_total(self):
        t = TX.build(_records(groups=self.done, a105=True), [], {})
        self.assertIsNone(_line(t.lines, "D36", "Building"))
        self.assertIsNotNone(_line(t.lines, "D36", "Floor", "2ND"), "the floors are still answered")


class AnswersAreKeptWithWhoGaveThem(unittest.TestCase):

    def setUp(self):
        _present()

    def _db(self, groups):
        db, _ = _evidence(groups=groups)
        return db

    def test_the_answer_route_stores_who_their_role_and_when(self):
        g = _groups({(3, "F1")})[0]
        db = self._db([g])
        body = spot_post.one(server, db, g["_id"], g["spots"][0]["id"], "yes")
        with patch.object(server, "db", db), patch.object(server, "audit_log", _noop):
            out = asyncio.run(server.answer_spot_question(PID, g["_id"], g["spots"][0]["id"], body,
                                                          current_user=MARIA))
        self.assertEqual(out["state"], "open", "every spot answered is not yet a count: the floor must be confirmed whole")
        stored = db["plan_spot_questions"].docs[0]["spots"][0]
        self.assertEqual((stored["answer"], stored["answered_by_name"], stored["answered_by_role"]),
                         ("yes", "Maria Lopez", "pm"))
        self.assertTrue(stored["answered_at"])

    def test_an_answer_for_a_voided_or_unknown_spot_is_409(self):
        from fastapi import HTTPException
        g = _groups({(3, "F1")})[0]
        for gid, sid, mutate in ((g["_id"], "nope", None), ("nope", g["spots"][0]["id"], None),
                                 (g["_id"], g["spots"][0]["id"], "void")):
            doc = dict(g, status=mutate) if mutate else g
            db = self._db([doc])
            with patch.object(server, "db", db), patch.object(server, "audit_log", _noop):
                with self.assertRaises(HTTPException) as cm:
                    asyncio.run(server.answer_spot_question(PID, gid, sid, spot_post.one(server, db, gid, sid, "yes"),
                                                            current_user=MARIA))
            self.assertEqual(cm.exception.status_code, 409)

    def test_the_list_route_gives_few_ranked_questions_with_progress_and_no_expert_words(self):
        db = self._db(_groups())
        from lib import plan_sheet_check as sc                  # (ranking here; the cap of three is tested on its own)
        with patch.object(server, "db", db), patch.object(server, "_spot_blockers", _no_blockers), \
                patch.object(sc, "MAX_QUESTIONS", 99):
            out = asyncio.run(server.list_spot_questions(PID, current_user=MARIA))
        self.assertEqual(out["state"], "ready")
        qs = out["questions"]
        self.assertGreaterEqual(len(qs), 9)
        self.assertLessEqual(len(qs), 40)
        self.assertEqual(qs[0]["question"], "Is this an F1 door?")
        self.assertEqual((qs[0]["number"], qs[0]["of"]), (1, len(qs)))
        self.assertIn("finishes", qs[0]["finishes"])
        self.assertEqual(out["summary"]["open"], sum(len(g["spots"]) for g in _groups()),
                         "every spot; 'are all tags circled' comes once they are answered")
        self.assertIn("quick question", out["summary"]["banner"])

    def test_a_not_sure_question_comes_back_later_not_never(self):
        g = _groups({(3, "F1")})[0]
        from lib import plan_spot_questions as Q
        g = Q.answer_spot(g, g["spots"][0]["id"], "not_sure", user_id="u", name="n", role="pm", now=NOW)
        db = self._db([g])
        with patch.object(server, "db", db), patch.object(server, "_spot_blockers", _no_blockers):
            out = asyncio.run(server.list_spot_questions(PID, current_user=MARIA))
        self.assertEqual(out["questions"][0]["answer"], "not_sure")


async def _noop(*a, **k):
    return None


async def _no_blockers(pid):
    return {}


class OnlyAdminsAndSiteManagersAreAsked(unittest.TestCase):

    ROUTES = {
        ("get", "/projects/{project_id}/spot-questions"),
        ("post", "/projects/{project_id}/spot-questions/prepare"),
        ("get", "/projects/{project_id}/spot-questions/{group_id}/{spot_id}/crop"),
        ("post", "/projects/{project_id}/spot-questions/{group_id}/{spot_id}/answer"),
    }

    def test_every_route_carries_the_plan_tools_gate(self):
        import ast
        tree = ast.parse((Path(server.__file__)).read_text(encoding="utf-8"))
        found = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.AsyncFunctionDef):
                for d in node.decorator_list:
                    if (isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute)
                            and d.func.attr in ("get", "post") and d.args
                            and isinstance(d.args[0], ast.Constant)):
                        found[(d.func.attr, d.args[0].value)] = (ast.unparse(d), ast.unparse(node.args))
        for key in sorted(self.ROUTES):
            with self.subTest(route=key):
                self.assertIn(key, found)
                deps, params = found[key]
                self.assertIn("Depends(get_project_admin_user)", params)
                self.assertIn("require_project_access", deps)
                self.assertIn("require_approved", deps)

    def test_super_cp_and_worker_are_refused_admin_pm_and_owner_pass(self):
        from fastapi import HTTPException

        def admits(user):
            try:
                asyncio.run(server.get_project_admin_user(user))
                return True
            except HTTPException as e:
                self.assertEqual(e.status_code, 403)
                return False
        self.assertTrue(admits({"role": "admin"}))
        self.assertTrue(admits({"role": server.ROLE_PM}))
        self.assertTrue(admits({"role": server.ROLE_PM, "pm_access": "assigned"}))
        self.assertFalse(admits({"role": server.ROLE_SUPERINTENDENT}))
        self.assertFalse(admits({"role": "cp"}))
        self.assertFalse(admits({"role": "worker"}))


class AnAnswerRebuildsTheCachedSummary(unittest.TestCase):
    """The takeoff summary is cached against every input of the build
    (test_takeoff_summary_cache): a person's answer is one."""

    def test_an_answer_changes_the_fingerprint_and_a_re_read_does_not(self):
        _present()
        from lib import plan_spot_questions as Q
        g = _groups({(3, "F1")})[0]
        db = AsyncFakeDB()
        db[Q.COLLECTION].docs.append(dict(g))
        with patch.object(server, "db", db):
            before = asyncio.run(server._takeoff_summary_fingerprint(PID))
            same = asyncio.run(server._takeoff_summary_fingerprint(PID))
            done = Q.answer_spot(g, g["spots"][0]["id"], "yes", user_id="u", name="n", role="pm", now=NOW)
            db[Q.COLLECTION].docs[0].update(spots=done["spots"], updated_at=NOW)
            after = asyncio.run(server._takeoff_summary_fingerprint(PID))
        self.assertEqual(before, same)
        self.assertNotEqual(before, after)


# ═══════════════════════════════════════════════════════════════════════════
# THE COUNT IS ONLY AS GOOD AS THE LIST OF PLACES. The printed-text counter can
# MISS a tag (stacked, split, under another word): Baily's 3rd-floor S36 has 43
# real pills and the text layer finds 41. A person who answers every question
# "yes" has then confirmed 41 - a wrong number with a person's name on it. So a
# group is a figure only after the person ALSO says the floor is COMPLETE: shown
# the whole floor with every counted tag boxed, "is every S36 on this floor boxed?"

class AFloorIsConfirmedOnlyWhenAPersonSaysEveryTagIsBoxed(unittest.TestCase):

    def setUp(self):
        _present()
        from lib import plan_spot_questions as Q
        self.Q = Q
        self.g = _groups({(3, "F1")})[0]

    def _ask(self, g, spot, a):
        return self.Q.answer_spot(g, spot, a, user_id="u-maria", name="Maria Lopez", role="pm", now=NOW)

    def test_every_spot_yes_without_the_completeness_answer_is_not_a_count(self):
        g = _answer_all(self.g, ["yes"], complete=None)
        self.assertEqual(self.Q.state(g), "open")
        self.assertIsNone(self.Q.confirmed_count(g))
        t = TX.build(_records(groups=[g]), [], {})
        self.assertIsNone(_line(t.lines, "F1", "Floor", "A-103|3RD"), "41-of-43 must not become a figure")
        self.assertIsNotNone(_line(t.refused, "F1", "Floor", "A-103|3RD"))

    def test_no_some_are_missing_keeps_it_refused_and_not_sure_too(self):
        for a in ("no", "not_sure"):
            g = _answer_all(self.g, ["yes"], complete=a)
            self.assertIsNone(self.Q.confirmed_count(g), a)
            t = TX.build(_records(groups=[g]), [], {})
            self.assertIsNone(_line(t.lines, "F1", "Floor", "A-103|3RD"), a)
            self.assertIsNotNone(_line(t.refused, "F1", "Floor", "A-103|3RD"), a)

    def test_yes_every_tag_is_boxed_makes_the_figure_and_names_the_person(self):
        g = _answer_all(self.g, ["yes"], complete="yes")
        self.assertEqual(self.Q.state(g), "complete")
        self.assertEqual(self.Q.confirmed_count(g), 16)
        t = TX.build(_records(groups=[g]), [], {})
        ln = _line(t.lines, "F1", "Floor", "A-103|3RD")
        self.assertEqual(ln.qty, 16)
        self.assertIn("confirmed by a person from the drawing", ln.check)

    def test_the_completeness_question_waits_for_every_spot_to_be_looked_at(self):
        g = _groups({(2, "D36")})[0]
        self.assertIsNone(self._ask(g, COMPLETE, "yes"), "five places are still unanswered")
        part = _answer_all(g, ["yes", "yes"], complete=None)
        self.assertIsNone(self._ask(part, COMPLETE, "yes"))

    def test_changing_a_spot_answer_takes_the_completeness_answer_back(self):
        g = _answer_all(self.g, ["yes"], complete="yes")
        again = self._ask(g, g["spots"][0]["id"], "no")
        self.assertEqual(self.Q.state(again), "open", "the picture the person judged has changed")
        self.assertIsNone((again.get("completeness") or {}).get("answer"))

    def test_the_provenance_names_who_confirmed_the_floor_whole(self):
        g = _answer_all(self.g, ["yes"], complete="yes")
        who = dict(g["completeness"])
        self.assertEqual((who["answer"], who["answered_by_name"], who["answered_by_role"]), ("yes", "Maria Lopez", "pm"))
        self.assertIn("Maria Lopez, Project Manager, 17 Dec 2026", self.Q.provenance(g))

    def test_the_list_has_one_completeness_question_last_in_each_group(self):
        from lib import plan_sheet_check as sc

        def listed(groups):
            db, _ = _evidence(groups=groups)
            with patch.object(server, "db", db), patch.object(server, "_spot_blockers", _no_blockers), \
                    patch.object(sc, "MAX_QUESTIONS", 99):
                return asyncio.run(server.list_spot_questions(PID, current_user=MARIA))["questions"]
        self.assertFalse([q for q in listed(_groups()) if q["kind"] != "spot"], "never while a place on the floors is open")
        qs = listed([_answer_all(g, ["yes"] * len(g["spots"]), complete=None) for g in _groups()])
        last = [q for q in qs if q["kind"] in ("complete", "complete_group")]
        self.assertTrue(last)
        sheet_of = {g["_id"]: g["sheet_number"] for g in _groups()}
        read = {g["sheet_number"] for g in _groups() if g["read_symbols"]}
        self.assertEqual(len(last), 1, "the set's floor looks are one question, its floors swiped through")
        c = last[0]
        self.assertEqual({sheet_of[m["group_id"]] for m in c["members"]}, read)
        self.assertEqual(c["question"], "Are all the door and window tags circled on each of these floors?")
        self.assertEqual({s_["kind"] for s_ in c["singles"]}, {"complete"})
        self.assertEqual(c["singles"][0]["buttons"], {"yes": "Yes, every one has a circle", "no": "No, one has no circle",
                                                      "not_sure": "Not sure"})
        self.assertIs(c["singles"][0]["tap"], True)
        for i_, q in enumerate(qs):                                             # after that floor's places
            if q is not c:
                self.assertEqual(q["kind"], "spot")
                self.assertLess(i_, qs.index(c))

    def test_the_answer_route_takes_the_completeness_answer_and_says_open_until_then(self):
        g = _groups({(3, "F1")})[0]
        db, _ = _evidence(groups=[g])
        with patch.object(server, "db", db), patch.object(server, "audit_log", _noop):
            a = asyncio.run(server.answer_spot_question(PID, g["_id"], g["spots"][0]["id"],
                                                        spot_post.one(server, db, g["_id"], g["spots"][0]["id"], "yes"), current_user=MARIA))
            b = asyncio.run(server.answer_spot_question(PID, g["_id"], COMPLETE,
                                                        spot_post.one(server, db, g["_id"], COMPLETE, "yes"), current_user=MARIA))
        self.assertEqual(a["state"], "open")
        self.assertEqual((b["state"], b["count"]), ("complete", 16))
        self.assertIn("confirmed by a person from the drawing", b["provenance"])
        stored = db["plan_spot_questions"].docs[0]["completeness"]
        self.assertEqual((stored["answer"], stored["answered_by_name"]), ("yes", "Maria Lopez"))

    def test_the_floor_picture_boxes_every_counted_tag_and_nothing_else(self):
        from PIL import Image

        class FakePage:
            width, height = 2592.0, 1728.0

            def render(self, clip, dpi):
                w = int((clip[2] - clip[0]) * dpi / 72)
                h = int((clip[3] - clip[1]) * dpi / 72)
                return Image.new("RGB", (w, h), (255, 255, 255))
        g = _answer_all(_groups({(3, "F1")})[0], ["yes"], complete=None)
        png = self.Q.render_floor(FakePage(), g, width_px=1200)
        im = Image.open(io.BytesIO(png)).convert("RGB")
        self.assertTrue(1100 <= im.width <= 1300)
        k = im.width / 2592.0
        green = (22, 163, 74)
        for sy in g["read_symbols"]:
            cx, cy = int((sy["box"][0] + sy["box"][2]) / 2 * k), int((sy["box"][1] + sy["box"][3]) / 2 * k)
            near = [im.getpixel((x, y)) for x in range(max(0, cx - 30), cx + 30) for y in range(max(0, cy - 30), cy + 30)
                    if 0 <= x < im.width and 0 <= y < im.height]
            self.assertIn(green, near, "a tag the app counted has no box")
        # the place a person said yes to is boxed too
        sp = g["spots"][0]
        cx, cy = int(sp["x"] * k), int(sp["y"] * k)
        near = [im.getpixel((x, y)) for x in range(cx - 30, cx + 30) for y in range(cy - 30, cy + 30)
                if 0 <= x < im.width and 0 <= y < im.height]
        self.assertTrue(any(p != (255, 255, 255) for p in near), "the yes place is not boxed")
        # a spot answered NO is not a counted tag: not boxed
        g2 = _answer_all(_groups({(3, "F1")})[0], ["no"], complete=None)
        im2 = Image.open(io.BytesIO(self.Q.render_floor(FakePage(), g2, width_px=1200))).convert("RGB")
        px = im2.getpixel((int(sp["x"] * k), int(sp["y"] * k)))
        self.assertEqual(px, (255, 255, 255))


# ═══════════════════════════════════════════════════════════════════════════
# A TYPICAL-FLOOR SHEET (#1098, operator ruling 2026-12-17): Baily A-105 is ONE
# drawing titled for floors 5, 6 and 7. One answer counts for each of them, and
# the line says so.

class ATypicalFloorIsAnsweredOnceAndCountedForEachFloor(unittest.TestCase):

    def setUp(self):
        _present()
        from lib import plan_spot_questions as Q
        self.Q = Q
        item = _health_sheet(TYPICAL[0], "D36", 9, 14)
        live = _live(2, "D36", 9, 14)
        self.group = Q.build_group(PID, item, _typical_page(), FAMILY, live, now=NOW, company_id=CID,
                                   typical=["5", "6", "7"])

    def test_the_group_knows_the_floors_it_stands_for_and_says_so_in_the_question(self):
        self.assertEqual(self.group["typical_levels"], ["5", "6", "7"])
        words = self.Q.question_text(self.group)
        self.assertIn("5, 6 and 7", words["help"])

    def test_the_provenance_says_typical_floor_answered_once_counted_for_floors(self):
        g = _answer_all(self.group, ["yes"] * 5)
        self.assertIn("typical floor \u2013 answered once, counted for floors 5, 6, 7", self.Q.provenance(g))
        self.assertIn("confirmed by a person from the drawing", self.Q.provenance(g))

    def test_one_answer_counts_for_each_of_floors_5_6_and_7(self):
        g = _answer_all(self.group, ["yes", "yes", "yes", "no", "yes"])
        recs = _records(groups=[g], typical=True)
        mine = [r for r in recs if (r.get("payload") or {}).get("person_group", {}).get("id") == g["_id"]]
        self.assertEqual(len(mine), 9 + 4)
        self.assertTrue(all(r["payload"]["typical_levels"] == ["5", "6", "7"] for r in mine))
        t = TX.build(recs, [], {})
        floors = [ln for ln in _dw(t.lines) if ln.tag.replace("Type ", "") == "D36" and ln.scope == "Floor"
                  and re.search(r"fifth|sixth|seventh|5|6|7", ln.level)]
        self.assertEqual(sorted(ln.qty for ln in floors), [13, 13, 13], [(ln.level, ln.qty) for ln in floors])
        for ln in floors:
            self.assertIn("typical floor \u2013 answered once, counted for floors 5, 6, 7", ln.check)

    def test_the_building_total_counts_the_typical_sheet_once_per_floor(self):
        g = _answer_all(self.group, ["yes"] * 5)
        others = []
        for lv, tag, *_ in REFUSED:
            if tag != "D36":
                continue
            gg = next(x for x in _groups() if x["tag"] == tag and x["sheet_number"] == FLOORS[lv][0])
            others.append(_answer_all(gg, ["yes"] * len(gg["spots"])))
        t = TX.build(_records(groups=[g] + others, typical=True), [], {})
        b = _line(t.lines, "D36", "Building")
        self.assertIsNotNone(b, [ln.reason for ln in _dw(t.refused) if ln.tag.endswith("D36")])
        # A-101 1 + 2nd 14 + 3rd 14 + 4th 14 + A-105 14 for each of floors 5, 6, 7
        self.assertEqual(b.qty, 1 + 14 + 14 + 14 + 14 * 3)

    def test_without_the_completeness_answer_the_typical_sheet_stays_refused(self):
        g = _answer_all(self.group, ["yes"] * 5, complete=None)
        t = TX.build(_records(groups=[g], typical=True), [], {})
        self.assertFalse([ln for ln in _dw(t.lines) if ln.tag.replace("Type ", "") == "D36"
                          and ln.scope == "Floor" and re.search(r"fifth|sixth|seventh|5|6|7", ln.level)])


# ═══════════════════════════════════════════════════════════════════════════
# THE BANNER MAY ONLY PROMISE WHAT ANSWERING EVERYTHING WOULD FINISH.

class TheBannerPromisesOnlyWhatTheAnswersFinish(unittest.TestCase):

    def setUp(self):
        _present()

    def _list(self, blockers=None, groups=None):
        db, _ = _evidence(groups=groups or _groups())

        async def blk(pid):
            return blockers or {}
        with patch.object(server, "db", db), patch.object(server, "_spot_blockers", blk):
            return asyncio.run(server.list_spot_questions(PID, current_user=MARIA))

    def test_every_tag_free_says_the_whole_building(self):
        out = self._list()
        n = out["summary"]["open"] + 1                  # and the one look at the floors, which comes after them
        self.assertEqual(out["summary"]["banner"],
                         f"{n} quick questions would finish the D36, F1 and G2 counts for the whole building")
        self.assertEqual(sorted(out["summary"]["would_finish"]["building"]), ["D36", "F1", "G2"])

    def test_a_tag_a_sheet_nobody_read_blocks_is_floor_counts_only_and_says_so(self):
        out = self._list(blockers={("filed", "D36"): ["sheets that could carry these symbols could not be read: A-106"]})
        w = out["summary"]["would_finish"]
        self.assertEqual(sorted(w["building"]), ["F1", "G2"])
        self.assertEqual([f["tag"] for f in w["floors_only"]], ["D36"])
        b = out["summary"]["banner"]
        self.assertIn("F1 and G2 counts for the whole building", b)
        self.assertIn("D36", b)
        self.assertIn("floor by floor", b)
        self.assertNotIn("finish your counts", b)

    def test_nothing_to_promise_when_nothing_is_open(self):
        out = self._list(groups=[_answer_all(_groups({(3, "F1")})[0], ["yes"])])
        self.assertEqual(out["summary"]["banner"], "")


class EveryPlaceTheAppKnowsIsAQuestionNotAMarkOnThePicture(unittest.TestCase):
    """Baily A-103 prints S36 43 times; the count reads 38, asks about 3 and sets 2 aside (tags buried under a
    dimension string). Those 2 are questions like any other, so "Yes, all boxed" cannot confirm a total that
    leaves them out."""

    def setUp(self):
        _present()
        from lib import plan_spot_questions as Q
        self.Q = Q

    def _group(self):
        # the pass printed 16 and read 13: the 3 left are the pass's own unseated places (a group never asks about
        # more places than the pass printed, so there are no "extra" ones beyond them)
        live = _live(3, "F1", 13, 16)
        live["unseated"] = [(900.0, 330.0), (1500.0, 900.0), (2200.0, 410.0)]
        return self.Q.build_group(PID, _health(3, "F1", 13, 16), _page(3), FAMILY, live, now=NOW, company_id=CID)

    def test_a_printed_place_nobody_counted_or_asked_about_is_found(self):
        words = [("S36", 100, 100, 130, 112), ("S36", 300, 100, 330, 112), ("S36", 500, 100, 530, 112),
                 ("S", 700, 100, 706, 112), ("36", 706, 100, 718, 112)]
        got = self.Q.uncounted_places(words, "S36", read_boxes=[(95, 95, 135, 117)], unseated=[(315.0, 106.0)])
        self.assertEqual(sorted(got), [(515.0, 106.0), (707.5, 106.0)], "the read one and the asked one are not repeated")

    def test_those_places_become_ordinary_spot_questions_and_the_pass_numbers_still_match(self):
        g = self._group()
        self.assertEqual(g["status"], "ready", "the extra places do not upset the match with the pass's own numbers")
        self.assertEqual(len(g["spots"]), 3, "the pass's own 3 unseated places")
        self.assertEqual([bool(x.get("extra")) for x in g["spots"]], [False, False, False])
        self.assertEqual(self.Q.question_text(g)["question"], "Is this an F1 door?")
        self.assertNotIn("other_places", g)

    def test_yes_all_boxed_without_answering_them_confirms_nothing(self):
        g = self._group()
        first = g["spots"][0]
        g = self.Q.answer_spot(g, first["id"], "yes", user_id=MARIA["id"], name=MARIA["full_name"],
                               role=MARIA["role"], now=NOW)
        self.assertIsNone(self.Q.answer_spot(g, COMPLETE, "yes", user_id=MARIA["id"], name=MARIA["full_name"],
                                             role=MARIA["role"], now=NOW), "2 places are still unanswered")
        self.assertEqual(self.Q.state(g), "open")
        self.assertIsNone(self.Q.confirmed_count(g))

    def test_not_sure_on_one_of_them_keeps_the_floor_refused(self):
        g = self._group()
        for sp, a in zip(g["spots"], ["yes", "yes", "not_sure"]):
            g = self.Q.answer_spot(g, sp["id"], a, user_id=MARIA["id"], name=MARIA["full_name"],
                                   role=MARIA["role"], now=NOW)
        g = self.Q.answer_spot(g, COMPLETE, "yes", user_id=MARIA["id"], name=MARIA["full_name"],
                               role=MARIA["role"], now=NOW)
        self.assertIsNone(self.Q.confirmed_count(g))

    def test_all_three_answered_then_the_floor_look_confirms_the_count_with_them(self):
        g = self._group()
        for sp in g["spots"]:
            g = self.Q.answer_spot(g, sp["id"], "yes", user_id=MARIA["id"], name=MARIA["full_name"],
                                   role=MARIA["role"], now=NOW)
        g = self.Q.answer_spot(g, COMPLETE, "yes", user_id=MARIA["id"], name=MARIA["full_name"],
                               role=MARIA["role"], now=NOW)
        self.assertEqual(self.Q.confirmed_count(g), 13 + 3)

    def test_the_floor_picture_carries_green_boxes_only(self):
        from PIL import Image

        class FakePage:
            width, height = 2592.0, 1728.0

            def render(self, clip, dpi):
                return Image.new("RGB", (int((clip[2] - clip[0]) * dpi / 72), int((clip[3] - clip[1]) * dpi / 72)),
                                 (255, 255, 255))
        g = self._group()
        im = Image.open(io.BytesIO(self.Q.render_floor(FakePage(), g, width_px=1200))).convert("RGB")
        colours = {c for _n, c in im.getcolors(maxcolors=1 << 20)}
        self.assertIn((22, 163, 74), colours)
        self.assertNotIn((234, 88, 12), colours)
        self.assertNotIn("orange", self.Q.complete_text(g)["help"])


class ATagCoveredByAnotherLabelIsAskedAsADoorNotAsAType(unittest.TestCase):
    """Baily A-103 APT 3C: the S36 pill is under the BATHROOM label's white mask. Nobody can see an S36
    there, so "Is this an S36 door?" invites a guess. What a person can see is a door swing."""

    def setUp(self):
        _present()
        from lib import plan_spot_questions as Q
        self.Q = Q

    WORDS = [("S", 100, 100, 106, 112), ("36", 106, 100, 118, 112),           # the covered tag, text bbox 100..118
             ("BATHROOM", 90, 98, 150, 114),                                   # the room label on top of it
             ("S36", 400, 100, 430, 112)]                                      # a clear one, nothing over it

    def test_a_tag_under_another_text_span_is_covered_and_names_the_label(self):
        self.assertEqual(self.Q.cover_of(self.WORDS, [], "S36", 109.0, 106.0), "BATHROOM")

    def test_a_clear_tag_is_not_covered(self):
        self.assertIsNone(self.Q.cover_of(self.WORDS, [], "S36", 415.0, 106.0))

    def test_a_slight_overlap_is_not_a_cover_and_a_filled_shape_alone_is_not_one_either(self):
        words = [("S36", 400, 100, 430, 112), ("P2", 424, 100, 440, 112)]           # 20% of the tag: still readable
        self.assertIsNone(self.Q.cover_of(words, [], "S36", 415.0, 106.0))
        mask = {"rect": (385, 92, 450, 122), "filled": True, "colour": (255, 255, 255)}
        self.assertIsNone(self.Q.cover_of([("S36", 400, 100, 430, 112)], [mask], "S36", 415.0, 106.0),
                          "a white shape is also what a tag's own pill is: not proof of a cover")
        self.assertEqual(self.Q.cover_of([("S36", 400, 100, 430, 112), ("2'-0\"", 405, 99, 428, 113)], [], "S36", 415.0, 106.0), "other text")

    def _group(self):
        live = _live(3, "F1", 13, 16)
        live["unseated"] = [(900.0, 330.0), (1500.0, 900.0), (2200.0, 410.0)]
        live["covers"] = [(1500.0, 900.0, "BATHROOM")]
        return self.Q.build_group(PID, _health(3, "F1", 13, 16), _page(3), FAMILY, live, now=NOW, company_id=CID)

    def test_the_covered_place_asks_is_there_a_door_and_the_visible_one_keeps_its_type_question(self):
        g = self._group()
        covered, clear = g["spots"][1], g["spots"][2]
        self.assertEqual(self.Q.question_text(g, g["spots"][0])["question"], "Is this an F1 door?")
        self.assertEqual(self.Q.question_text(g, clear)["question"], "Is this an F1 door?")
        w = self.Q.question_text(g, covered)
        self.assertEqual(w["question"], "Is there a door here?")
        self.assertEqual((w["yes"], w["no"], w["not_sure"]), ("Yes, there is a door", "No door", "Not sure"))
        self.assertIn('says "F 1" here', w["callout"])
        self.assertIn("covered by the BATHROOM label", w["callout"])

    def test_the_provenance_says_the_type_came_from_the_drawings_text_and_the_door_from_a_person(self):
        g = _answer_all(self._group(), ["yes", "yes", "yes"])
        self.assertIn("door type F1 from the drawing's own text (covered on the printed sheet); door confirmed by Maria Lopez", self.Q.provenance(g))
        recs = self.Q.located_records(g)
        covered = [r for r in recs if "covered on the printed sheet" in r["how"]]
        self.assertEqual(len(covered), 1)
        self.assertTrue(covered[0]["how"].startswith("door type F1 from the drawing's own text (covered on the printed sheet); door confirmed by Maria Lopez"))
        other = [r for r in recs if r["count_basis"] == "person" and r not in covered]
        self.assertTrue(all("confirmed by a person from the drawing" in r["how"] for r in other))

    def test_the_crop_carries_the_quote_and_a_pointer(self):
        from PIL import Image

        class FakePage:
            width, height = 2592.0, 1728.0

            def render(self, clip, dpi):
                return Image.new("RGB", (int((clip[2] - clip[0]) * dpi / 72), int((clip[3] - clip[1]) * dpi / 72)), (255, 255, 255))
        g = self._group()
        plain = Image.open(io.BytesIO(self.Q.render_crop(FakePage(), g, g["spots"][2]))).convert("RGB")
        hid = Image.open(io.BytesIO(self.Q.render_crop(FakePage(), g, g["spots"][1]))).convert("RGB")
        self.assertGreater(hid.height, plain.height, "a band with the drawing's words is added under the picture")
        self.assertIn((185, 28, 28), {c for _n, c in hid.getcolors(maxcolors=1 << 20)}, "the pointer is drawn")


class NeverAQuestionThePictureCannotSettle(unittest.TestCase):
    """A tag under a dimension string or a note (a louvered double closet door under 2'-0" and 36") cannot be
    judged by a person from the picture, so nothing in that group is asked and the floor stays refused with a
    plain reason. Only a ROOM LABEL on top of the tag leaves a place a person can answer."""

    def setUp(self):
        _present()
        from lib import plan_spot_questions as Q
        self.Q = Q

    def _group(self, cover):
        live = _live(2, "D36", 9, 14)
        live["covers"] = [(live["unseated"][0][0], live["unseated"][0][1], cover)]
        return self.Q.build_group(PID, _health(2, "D36", 9, 14), _page(2), FAMILY, live, now=NOW, company_id=CID)

    def test_only_a_room_label_is_a_cover_a_person_can_look_past(self):
        words = lambda t: [("D36", 400, 100, 430, 112), (t, 395, 98, 440, 114)]
        for room in ("BATHROOM", "KITCHENETTE", "CORRIDOR", "BEDROOM"):
            self.assertEqual(self.Q.cover_of(words(room), [], "D36", 415.0, 106.0), room)
        for other in ("2'-0\"4\"", "INTERCOM", "FRSC", "1008.4.4", "84\""):
            self.assertEqual(self.Q.cover_of(words(other), [], "D36", 415.0, 106.0), "other text", other)

    def test_a_group_with_a_place_under_other_text_asks_nothing_and_says_why(self):
        g = self._group("other text")
        self.assertEqual(g["status"], "unaskable")
        self.assertEqual(self.Q.rank([g])["batch"], [])
        self.assertEqual(self.Q.unaskable_sentence(g),
                         "D36 on the 2nd floor: 1 tag is printed under other text, so it cannot be checked from a picture. Count it on the drawing")
        self.assertEqual(self._group("BATHROOM")["status"], "ready")

    def test_the_takeoff_names_the_reason_and_the_total_stays_refused_even_if_the_rest_were_answered(self):
        g = self._group("other text")
        g = dict(g, spots=[dict(sp, answer="yes", answered_by=MARIA["id"], answered_by_name=MARIA["full_name"],
                                answered_by_role=MARIA["role"], answered_at=NOW) for sp in g["spots"]])
        db, page_ids = _evidence(groups=[g])
        with patch.object(server, "db", db), patch.object(server, "_glyph_page_ids", page_ids):
            recs = asyncio.run(server._glyph_evidence(PID, "", everything=True))
        t = TX.build(recs, [], {})
        ln = _line(t.refused, "D36", "Floor", "2ND")
        self.assertIsNotNone(ln)
        self.assertIn("1 tag is printed under other text, so it cannot be checked from a picture. Count it on the drawing", ln.reason)
        self.assertIsNone(_line(t.lines, "D36", "Floor", "2ND"))
        _at_least(self, t, "D36")

    def test_the_banner_never_claims_a_tag_whose_every_sheet_is_unaskable(self):
        D = self._group("other text")
        S = _groups({(3, "F1")})[0]
        items = [_health(2, "D36", 9, 14), _health(3, "F1", 15, 16)]
        fin = self.Q.would_finish([D, S], {}, items)
        self.assertNotIn("D36", fin["building"] + [x["tag"] for x in fin["floors_only"]])
        self.assertEqual(fin["building"] + [x["tag"] for x in fin["floors_only"]], ["F1"])
        self.assertNotIn("D36", self.Q.banner(5, fin))

    def test_the_neighbouring_green_boxes_say_already_counted(self):
        from PIL import Image

        class FakePage:
            width, height = 2592.0, 1728.0

            def render(self, clip, dpi):
                return Image.new("RGB", (int((clip[2] - clip[0]) * dpi / 72), int((clip[3] - clip[1]) * dpi / 72)), (255, 255, 255))
        live = _live(2, "D36", 9, 14)
        g = self.Q.build_group(PID, _health(2, "D36", 9, 14), _page(2), FAMILY, live, now=NOW, company_id=CID)
        sp = g["spots"][0]
        # put one counted symbol inside the crop so a green box is drawn
        sym = {"x": sp["x"] + 40, "y": sp["y"], "box": [sp["x"] + 30, sp["y"] - 8, sp["x"] + 50, sp["y"] + 8], "shape": "rect"}
        g = dict(g, read_symbols=[sym])
        im = Image.open(io.BytesIO(self.Q.render_crop(FakePage(), g, sp))).convert("RGB")
        greens = dict((c, n) for n, c in im.getcolors(maxcolors=1 << 22)).get((22, 163, 74), 0)
        plain = Image.open(io.BytesIO(self.Q.render_crop(FakePage(), dict(g, read_symbols=[]), sp))).convert("RGB")
        self.assertGreater(greens, 3000, "a green chip (not just the 4 px outline) labels the box")
        self.assertNotIn((22, 163, 74), {c for _n, c in plain.getcolors(maxcolors=1 << 22)})


class TheCropShowsTheExactSpot(unittest.TestCase):

    def test_the_crop_is_a_png_of_the_spot_with_the_tag_highlighted(self):
        _present()
        from PIL import Image
        from lib import plan_spot_questions as Q

        class FakePage:
            width, height = 2592.0, 1728.0

            def render(self, clip, dpi):
                w = int((clip[2] - clip[0]) * dpi / 72)
                h = int((clip[3] - clip[1]) * dpi / 72)
                return Image.new("RGB", (w, h), (255, 255, 255))
        g = _groups({(2, "D36")})[0]
        png = Q.render_crop(FakePage(), g, g["spots"][0], width_px=600)
        im = Image.open(io.BytesIO(png)).convert("RGB")
        self.assertTrue(500 <= im.width <= 700)
        # the highlight is yellow somewhere in the picture, the page white elsewhere
        px = im.getdata()
        self.assertTrue(any(p == (250, 204, 21) for p in px), "no yellow highlight drawn")
        self.assertEqual(Q.crop_box(2592, 1728, 5, 5)[:2], (0.0, 0.0), "the crop stays on the page")
        x0, y0, x1, y1 = Q.crop_box(2592, 1728, 2590, 1725)
        self.assertLessEqual(x1, 2592)
        self.assertLessEqual(y1, 1728)


if __name__ == "__main__":
    unittest.main()
