"""PR #1133, 2026-12-22: a read that raises, times out or comes back short never says a plan has no slab note, never
changes a stored answer, and is never kept."""
from __future__ import annotations

import asyncio
import contextlib
import re
from unittest.mock import patch

import pytest
from bson import ObjectId

from lib import plan_deck_height as dh
from lib import plan_takeoff_cache as tc
from tests import test_deck_height as U
from tests import test_deck_height_routes as R

server = R.server
MODES = ("raise", "timeout", "part")
NONE_FOUND = "found no slab note"
UNCHECKED = "could not check S-204.00 for a slab note just now. Try again in a few minutes."


def _records():
    plan = lambda q, sheet, title, page: U.rec(q, sheet, title, page=page)
    legend = [dict(r, page_id="pw", sheet_number="A-601.00", sheet_title="PARTITION TYPES") for r in U.LEGEND]
    return legend + [
        plan('SLAB THICKNESS AT FLOOR, U.O.N.: 8"', "S-202.00", "2ND FLOOR FRAMING PLAN", "s202"),
        plan("BEAM SCHEDULE", "S-204.00", "3RD FLOOR FRAMING PLAN", "s204"),
        plan("SEE SLAB NOTES", "S-001.00", "GENERAL NOTES", "s001"),
    ]


class Site:
    """the real routes and the real build over a fake database, with one read made to fail on demand"""
    def __init__(self):
        self.h = R.Harness()
        self.db = self.h.db
        self.pid = str(R.PROJ)
        self.db["plan_records"].docs.clear()
        for i, r in enumerate(_records()):
            self.db["plan_records"].docs.append(dict(r, _id=ObjectId(), project_id=self.pid, ordinal=i, created_at="2026-12-01"))
        for page, sheet, title in (("s202", "S-202.00", "2ND FLOOR FRAMING PLAN"), ("s204", "S-204.00", "3RD FLOOR FRAMING PLAN"),
                                   ("s001", "S-001.00", "GENERAL NOTES"), ("pw", "A-601.00", "PARTITION TYPES")):
            self.db.document_page_index.docs.append({"_id": page, "project_id": self.pid, "sheet_number": sheet, "sheet_title": title,
                                                     "file_id": "f", "file_hash": "h", "page_number": 1, "text_source": "vector"})

    @contextlib.contextmanager
    def live(self, fail=None, mode="raise"):
        async def pages(p, **kw):
            return ["s202", "s204", "s001", "pw"]

        async def levels(*a, **k):
            return [{"sheet_number": "A-302.00", "sheet_title": "SECTION", "page_id": "sec", "payload": {"levels": [], "floor_to_floor": [
                {"from": f"{a} FLOOR", "to": f"{b} FLOOR", "from_token": f"FLOOR_{a[0]}", "to_token": f"FLOOR_{b[0]}", "inches": 124,
                 "text": "10'-4\""} for a, b in (("1ST", "2ND"), ("2ND", "3RD"))]}}]

        async def proof(*a, **k):
            return True

        async def mark(*a, **k):
            return "one"
        col = self.db["plan_records"]
        find, count = type(col).find.__get__(col), type(col).count_documents.__get__(col)
        kinds = {dh.SLAB_MENTION: "mentions", dh.retrieval_regex(): "main", dh.legend_context_regex(): "legend"}

        def hit(flt):
            q = (flt or {}).get("quote")
            return isinstance(q, dict) and kinds.get(q.get("$regex")) == fail

        def finding(flt=None, *a, **k):
            cur = find(flt, *a, **k)
            if hit(flt):
                if mode == "part":
                    cur._docs = cur._docs[:max(0, len(cur._docs) - 1)]
                else:
                    async def boom(n=None):
                        raise (asyncio.TimeoutError() if mode == "timeout" else RuntimeError("read"))
                    cur.to_list = boom
            return cur

        async def levels_boom(*a, **k):
            raise (asyncio.TimeoutError() if mode == "timeout" else RuntimeError("read"))
        col.find = finding
        try:
            with patch.object(server, "db", self.db), patch.object(server, "_current_record_page_ids", pages), \
                    patch.object(server, "_level_evidence", levels_boom if fail == "levels" else levels), \
                    patch.object(server, "_deck_levels_are_proof", proof), patch.object(server, "_coll_mark", mark):
                yield
        finally:
            col.find = find

    def call(self, method, path, fail=None, mode="raise", **kw):
        tok = server.create_token(str(self.h.users["admin"]["_id"]), self.h.users["admin"]["email"], "admin", company_id=R.CO)

        async def go():
            import httpx
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app, raise_app_exceptions=False), base_url="http://t") as c:
                return await c.request(method, f"/api/projects/{self.pid}/{path}", headers={"Authorization": f"Bearer {tok}"}, **kw)
        with self.live(fail, mode):
            return asyncio.run(go())

    def stored(self):
        return [dict(d) for d in self.db[dh.COLLECTION].docs]


def _answered():
    server._DECK_BUILT.clear()
    s = Site()
    body = s.call("GET", "deck-height-questions").json()
    assert body["questions"] and body["no_slab"], body
    q = body["questions"][0]
    r = s.call("POST", f"deck-height-questions/{q['id']}/answer",
               json={"choice": "slab:9", "evidence": q["evidence"], "floor_revs": q["floor_revs"]})
    assert r.status_code == 200, r.text
    server._DECK_BUILT.clear()
    return s


def _whys(body):
    return " ".join(x["line"] for x in body["no_slab"])


def test_a_good_read_still_says_what_is_on_the_plan():
    s = _answered()
    body = s.call("GET", "deck-height-questions").json()
    assert NONE_FOUND in _whys(body) and "just now" not in _whys(body), body


@pytest.mark.parametrize("mode", MODES)
def test_the_slab_note_read_fails(mode):
    s = _answered()
    good = s.call("GET", "deck-height-questions").json()
    before = s.stored()
    server._DECK_BUILT.clear()
    r = s.call("GET", "deck-height-questions", "mentions", mode)
    assert r.status_code == 200, r.text
    body = r.json()
    words = _whys(body)
    assert NONE_FOUND not in words and UNCHECKED in words, words
    assert all("just now" in x["line"] and x["other"]["label"] == "Enter the slab thickness" for x in body["no_slab"]), body
    # the questions, what they show and what was answered are what a good read gives
    assert body["questions"] == good["questions"] and s.stored() == before
    # not kept: the next good request says what is on the plan
    again = s.call("GET", "deck-height-questions").json()
    assert NONE_FOUND in _whys(again) and "just now" not in _whys(again), again


@pytest.mark.parametrize("mode", MODES)
def test_the_slab_note_read_fails_on_the_takeoff(mode):
    s = _answered()
    with s.live("mentions", mode):
        deck = asyncio.run(server._deck_height_for_takeoff(s.pid))
    why = " ".join(w for _f, w in deck["no_slab"].values())
    assert NONE_FOUND not in why and UNCHECKED in why and deck["notes_unchecked"], why


@pytest.mark.parametrize("fail,mode", [("main", m) for m in MODES] + [("legend", m) for m in MODES] + [("levels", "raise"), ("levels", "timeout")])
def test_a_failed_read_is_try_again_and_changes_nothing(fail, mode):
    s = _answered()
    good = s.call("GET", "deck-height-questions").json()
    before = s.stored()
    server._DECK_BUILT.clear()
    r = s.call("GET", "deck-height-questions", fail, mode)
    assert r.status_code == 503 and "Try again" in r.json()["detail"], (r.status_code, r.text[:200])
    q = good["questions"][0]
    p = s.call("POST", f"deck-height-questions/{q['id']}/answer", fail, mode,
               json={"choice": "slab:12", "evidence": q["evidence"], "floor_revs": q["floor_revs"]})
    assert p.status_code == 503 and s.stored() == before, (p.status_code, p.text[:200])
    with s.live(fail, mode), pytest.raises(server.HTTPException):
        asyncio.run(server._deck_height_for_takeoff(s.pid))
    assert s.call("GET", "deck-height-questions").json() == good


def test_a_summary_built_without_the_notes_is_served_and_not_kept():
    store: dict = {}
    built = []

    async def fp():
        return "same"

    async def build():
        built.append(1)
        return {"n": len(built), "_do_not_keep": len(built) == 1}
    got = [asyncio.run(tc.get_or_build("p", fp, build, cache=store))[0] for _ in range(3)]
    assert [g["n"] for g in got] == [1, 2, 2], got
    assert "_do_not_keep" not in got[0]


# ── a floor with no question, after a person entered its slab ───────────────────────────────────────────────────────

def _quiet(s):
    return next(x for x in s.call("GET", "deck-height-questions").json()["no_slab"] if x["floor"] == "2nd floor")


def _enter(s, x, choice="slab:10", **kw):
    return s.call("POST", f"deck-height-questions/{x['question_id']}/answer",
                  json={"choice": choice, "evidence": x["evidence"], "floor_revs": x["floor_revs"]}, **kw)


def _add(s, quote, sheet, title, page):
    n = len(s.db["plan_records"].docs)
    s.db["plan_records"].docs.append(dict(U.rec(quote, sheet, title, page=page), _id=ObjectId(), project_id=s.pid, ordinal=n,
                                          created_at="2026-12-02"))
    server._DECK_BUILT.clear()


def _third(s):
    return next(q for q in s.call("GET", "deck-height-questions").json()["questions"] if q["floor"].endswith("2nd floor"))


def test_an_entered_floor_keeps_its_true_reason():
    server._DECK_BUILT.clear()
    s = Site()
    assert _enter(s, _quiet(s)).status_code == 200
    q = _third(s)
    assert NONE_FOUND in q["where"] and "could not read" not in q["where"] + q["why"], (q["where"], q["why"])
    assert all("could not be read" not in p["label"] for p in q["pictures"]), q["pictures"]


def test_a_new_slab_note_reopens_an_entered_value():
    server._DECK_BUILT.clear()
    s = Site()
    assert _enter(s, _quiet(s)).status_code == 200
    assert _third(s)["answer"] == "yes"
    _add(s, "SLAB: SEE SCHEDULE", "S-204.00", "3RD FLOOR FRAMING PLAN", "s204")
    body = s.call("GET", "deck-height-questions").json()
    q = next((q for q in body["questions"] if q["floor"].endswith("2nd floor")), None)
    assert q is not None and q["answer"] is None and "slab note" in q["changed"], body
    assert "no longer in the set" not in q["where"], q["where"]


@pytest.mark.parametrize("mode", MODES)
def test_an_entry_is_neither_dropped_nor_stored_while_the_notes_cannot_be_read(mode):
    server._DECK_BUILT.clear()
    s = Site()
    x = _quiet(s)
    server._DECK_BUILT.clear()
    r = _enter(s, x, fail="mentions", mode=mode)
    assert r.status_code == 503 and s.stored() == [], (r.status_code, r.text[:200])
    assert _enter(s, x).status_code == 200
    before = s.stored()
    server._DECK_BUILT.clear()
    r = s.call("GET", "deck-height-questions", "mentions", mode)
    assert r.status_code == 503 and s.stored() == before, r.text[:200]
    assert _third(s)["answer"] == "yes"


def test_every_note_shown_under_a_floor_is_part_of_its_evidence():
    def quiet(mentions):
        built = dh.build_questions("p", U.LEVELS, [], dh.full_height_types(U.LEGEND), mentions=mentions)
        return built["quiet"][1]
    note = {"sheet": "S-001.00", "quote": "SLAB: SEE SCHEDULE", "tokens": ["*"], "foundation": False}
    bare, noted = quiet([]), quiet([note])
    assert noted["slab_notes"] and bare["evidence"]["hash"] != noted["evidence"]["hash"], (bare["evidence"], noted["evidence"])
    said = dh.evidence_changes(bare["evidence"], noted["evidence"])
    assert said == ["S-001 has a slab note that was not shown when this was answered."], said


def test_keep_still_works_after_back():
    server._DECK_BUILT.clear()
    s = Site()
    assert _enter(s, _quiet(s)).status_code == 200
    _add(s, "SLAB: SEE SCHEDULE", "S-204.00", "3RD FLOOR FRAMING PLAN", "s204")
    q = _third(s)
    keep = next(o["id"] for o in q["options"] if o["id"].startswith("kept:"))

    def post(q, choice, revs):
        return s.call("POST", f"deck-height-questions/{q['id']}/answer",
                      json={"choice": choice, "evidence": q["evidence"], "floor_revs": revs})
    first = post(q, "slab:12", q["floor_revs"])
    assert first.status_code == 200, first.text
    back = post(q, keep, first.json()["floor_revs"])
    assert back.status_code == 200 and "10\"" in back.json()["provenance"], back.text


def test_none_was_found_is_not_said_beside_a_plan_left_untied():
    why = dh._why_not_asked([{"structural": True, "sheet": "S-205", "why": "floor"}], set())
    assert why == "S-205 is a structural plan, but the app could not tell which floor it is.", why
    assert "No structural plan" in dh._why_not_asked([], set())


def test_the_screen_reads_the_floors_again_after_a_refused_entry():
    import pathlib
    jsx = (pathlib.Path(__file__).parents[2] / "frontend/app/projects/[id]/plan-questions.jsx").read_text(encoding="utf-8")
    body = jsx[jsx.index("const enterSlab"):jsx.index("const scrollRef")]
    assert "status === 409" in body and body.index("status === 409") < body.index("await load();", body.index("status === 409")), body
