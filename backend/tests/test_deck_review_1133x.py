"""PR #1133, 2026-12-23: NO database read the slab paths depend on can fail quietly.

Everything `_deck_build`, `_deck_get`, `_slab_contradictions` and the slab answer route read, directly or through helpers,
is listed in READS. Each is made to raise, time out and hand back nothing, through the real routes and the real reading
functions (only the database is a fake): "try again", stored answers unchanged, nothing kept in memory, and the next
good read gives what it gave before.

Not on the list, and why: the sign-in and project-access reads in front of every route (they refuse the request, nothing
is built). The measured-walls reads behind the floors with no question are held to the same whole-read rule but do not
refuse the request: when one fails or comes back short, no floor is left out (WALL_READS, below)."""
from __future__ import annotations

import asyncio
import contextlib
from unittest.mock import patch

import pytest
from bson import ObjectId

from lib import plan_deck_height as dh
from tests import test_deck_height as U
from tests import test_deck_height_routes as R

server = R.server
MODES = ("raise", "timeout", "none")
RECORDS, PAGES, FILES, ANSWERS = "plan_records", "document_page_index", "project_files", dh.COLLECTION


def _quote_is(pattern):
    return lambda flt, proj: isinstance((flt or {}).get("quote"), dict) and flt["quote"].get("$regex") == pattern()


def _keys(*names):
    return lambda flt, proj: set(flt or {}) == set(names)


def _proj(*names):
    return lambda flt, proj: set(proj or {}) == set(names)


def _live(flt, proj):
    return "index_status.state" in (flt or {})


def _tracks(flt, proj):
    return isinstance((flt or {}).get("drawing_track"), dict) and "$in" in flt["drawing_track"]


def _marks(flt, proj):
    return "$or" in (flt or {}) and isinstance(flt.get("page_id"), dict)


def _mark_pieces(flt, proj):
    return set(flt or {}) == {"project_id", "$or"}


def _proof(flt, proj):
    return "$or" in (flt or {}) and isinstance(flt.get("page_id"), str)


def _neighbour(flt, proj):
    return set(flt or {}) == {"project_id", "page_id"} and isinstance(flt["page_id"], str)


#: (what it is, collection, operation, which call)
READS = [
    ("fingerprint: how many records", RECORDS, "count_documents", _keys("project_id")),
    ("fingerprint: the newest record", RECORDS, "find_one", _keys("project_id")),
    ("fingerprint: pages, counted", PAGES, "count_documents", _keys("project_id")),
    ("fingerprint: pages", PAGES, "find", _proj("superseded_by", "page_complete")),
    ("fingerprint: files, counted", FILES, "count_documents", _keys("project_id")),
    ("fingerprint: files", FILES, "find", lambda f, p: set(f) == {"project_id"}),
    ("stored answers, counted", ANSWERS, "count_documents", _keys("project_id")),
    ("stored answers", ANSWERS, "find", _keys("project_id")),
    ("live files, counted", FILES, "count_documents", _live),
    ("live files", FILES, "find", _live),
    ("drawing tracks, counted", FILES, "count_documents", _tracks),
    ("drawing tracks", FILES, "find", _tracks),
    ("current pages, counted", PAGES, "count_documents", lambda f, p: "file_id" in f),
    ("current pages", PAGES, "find", _proj("_id")),
    ("other track's hidden pages", PAGES, "find", _proj("_id", "sheet_number", "file_id")),
    ("slab and wall records, counted", RECORDS, "count_documents", _quote_is(dh.retrieval_regex)),
    ("slab and wall records", RECORDS, "find", _quote_is(dh.retrieval_regex)),
    ("legend records, counted", RECORDS, "count_documents", _quote_is(dh.legend_context_regex)),
    ("legend records", RECORDS, "find", _quote_is(dh.legend_context_regex)),
    ("neighbour rows, counted", RECORDS, "count_documents", _neighbour),
    ("neighbour rows", RECORDS, "find", _neighbour),
    ("page index, counted", PAGES, "count_documents", _keys("project_id")),
    ("page index", PAGES, "find", lambda f, p: "text_source" in (p or {})),
    ("level marks, counted", RECORDS, "count_documents", _marks),
    ("level marks", RECORDS, "find", _marks),
    ("level mark name pieces, counted", RECORDS, "count_documents", _mark_pieces),
    ("level mark name pieces", RECORDS, "find", _mark_pieces),
    ("level proof rows, counted", RECORDS, "count_documents", _proof),
    ("level proof rows", RECORDS, "find", _proof),
]
#: read by the answer route only
ANSWER_READS = [("the project's company", "projects", "find_one", lambda f, p: set(p or {}) == {"company_id"})]
#: the extra read of slab notes: ruled 2026-12-22, its failure keeps the screen and says the note was not checked
NOTES_READS = [("slab notes, counted", RECORDS, "count_documents", _quote_is(lambda: dh.SLAB_MENTION)),
               ("slab notes", RECORDS, "find", _quote_is(lambda: dh.SLAB_MENTION))]


class Fail:
    """makes the calls of one read raise, time out or return None; counts how often it was reached"""
    def __init__(self, db, read, mode, skip=0):
        _what, self.name, self.op, self.which = read
        self.col, self.mode, self.skip, self.hits = db[self.name], mode, skip, 0

    def _bad(self):
        if self.mode == "none":
            return None
        raise (asyncio.TimeoutError() if self.mode == "timeout" else RuntimeError("read"))

    def _mine(self, flt, proj):
        if not self.which(flt, proj):
            return False
        self.hits += 1
        return self.hits > self.skip

    def __enter__(self):
        plain = getattr(self.col, self.op)
        self.plain = self.col.__dict__.get(self.op)
        if self.op == "find":
            def find(flt=None, projection=None, *a, **k):
                cur = plain(flt, projection, *a, **k)
                if self._mine(flt, projection):
                    async def to_list(n=None):
                        return self._bad()
                    cur.to_list = to_list
                return cur
            setattr(self.col, self.op, find)
        else:
            async def one(flt=None, projection=None, *a, **k):
                if self._mine(flt, projection):
                    return self._bad()
                return await (plain(flt, projection, *a, **k) if self.op == "find_one" else plain(flt, *a, **k))
            setattr(self.col, self.op, one)
        return self

    def __exit__(self, *exc):
        if self.plain is None:
            del self.col.__dict__[self.op]
        else:
            setattr(self.col, self.op, self.plain)


class Site:
    """the real app and the real reading functions over a fake database"""
    def __init__(self):
        self.h = R.Harness()
        self.db = self.h.db
        self.pid = str(R.PROJ)
        fid, other = ObjectId(), ObjectId()
        self.db[FILES].docs.extend([{"_id": fid, "project_id": self.pid, "name": "set.pdf"},
                                    {"_id": other, "project_id": self.pid, "name": "owner.pdf", "drawing_track": "post_co"}])
        for page, sheet, title, f in (("s202", "S-202.00", "2ND FLOOR FRAMING PLAN", fid), ("s204", "S-204.00", "3RD FLOOR FRAMING PLAN", fid),
                                      ("s001", "S-001.00", "GENERAL NOTES", fid), ("pw", "A-601.00", "PARTITION TYPES", fid),
                                      ("sec", "A-302.00", "BUILDING SECTION", fid), ("o1", "A-900.00", "OWNER PLAN", other)):
            self.db[PAGES].docs.append({"_id": page, "project_id": self.pid, "sheet_number": sheet, "sheet_title": title,
                                        "file_id": str(f), "file_hash": "h", "page_number": 1, "text_source": "vector"})
        self.db[RECORDS].docs.clear()
        legend = [dict(r, page_id="pw", sheet_number="A-601.00", sheet_title="PARTITION TYPES") for r in U.LEGEND]
        plan = lambda q, sheet, title, page: U.rec(q, sheet, title, page=page)
        marks = [plan(q, "A-302.00", "BUILDING SECTION", "sec") for q in
                 ("FIRST FLOOR 33.37' 0'-0\"", "SECOND FLOOR 43.70' +10'-4\"", "THIRD FLOOR 54.04' +20'-8\"", "FOURTH FLOOR 64.37' +31'-0\"", "ROOF", "(+31' - 0\")")]
        rows = legend + marks + [
            plan('SLAB THICKNESS AT FLOOR, U.O.N.: 8"', "S-202.00", "2ND FLOOR FRAMING PLAN", "s202"),
            plan("SLAB THICKNESS", "S-204.00", "3RD FLOOR FRAMING PLAN", "s204"),
            plan("SEE SLAB NOTES", "S-001.00", "GENERAL NOTES", "s001"),
        ]
        for i, r in enumerate(rows):
            self.db[RECORDS].docs.append(dict(r, _id=ObjectId(), project_id=self.pid, ordinal=i, created_at="2026-12-01"))

    def call(self, method, path, **kw):
        tok = server.create_token(str(self.h.users["admin"]["_id"]), self.h.users["admin"]["email"], "admin", company_id=R.CO)

        async def go():
            import httpx
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app, raise_app_exceptions=False), base_url="http://t") as c:
                return await c.request(method, f"/api/projects/{self.pid}/{path}", headers={"Authorization": f"Bearer {tok}"}, **kw)
        with patch.object(server, "db", self.db):
            return asyncio.run(go())

    def listed(self):
        r = self.call("GET", "deck-height-questions")
        assert r.status_code == 200, r.text[:300]
        return r.json()

    def stored(self):
        return [dict(d) for d in self.db[ANSWERS].docs]


def _answered():
    server._DECK_BUILT.clear()
    s = Site()
    q = next(q for q in s.listed()["questions"] if q["options"])          # the floor whose plan prints 8"
    yes = q["options"][0]
    body = {"choice": yes["id"], "evidence": q["evidence"], "floor_revs": q["floor_revs"]}
    r = s.call("POST", f"deck-height-questions/{q['id']}/answer", json=body)
    assert r.status_code == 200, r.text
    server._DECK_BUILT.clear()
    return s


def _post(s, q, choice="slab:12"):
    return s.call("POST", f"deck-height-questions/{q['id']}/answer",
                  json={"choice": choice, "evidence": q["evidence"], "floor_revs": q["floor_revs"]})


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("read", READS, ids=[r[0] for r in READS])
def test_a_failed_read_is_try_again_everywhere(read, mode):
    s = _answered()
    good, before = s.listed(), s.stored()
    q = good["questions"][0]
    for name, act in (("list", lambda: s.call("GET", "deck-height-questions")), ("answer", lambda: _post(s, q)),
                      ("differences", lambda: s.call("GET", "drawing-disagreements"))):
        server._DECK_BUILT.clear()
        with Fail(s.db, read, mode) as f:
            r = act()
        assert f.hits, f"{read[0]}: never reached by {name}"
        if name == "differences":
            assert r.status_code == 200 and r.json()["slab_unread"] == server.SLAB_DIFF_UNREAD, (r.status_code, r.text[:200])
            assert r.json()["state"] in ("found", "unread"), r.json()["state"]
        else:
            assert r.status_code == 503 and "Try again" in r.json()["detail"], (name, r.status_code, r.text[:200])
        assert s.stored() == before and not server._DECK_BUILT, name
    server._DECK_BUILT.clear()
    with Fail(s.db, read, mode), patch.object(server, "db", s.db), pytest.raises(server.HTTPException):
        asyncio.run(server._deck_height_for_takeoff(s.pid))
    assert s.listed() == good


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("read", ANSWER_READS + [READS[6], READS[7]], ids=["company", "answers counted", "answers"])
def test_a_failed_read_at_the_save_stores_nothing(read, mode):
    """the reads the answer route makes itself, after the question was built"""
    s = _answered()
    good, before = s.listed(), s.stored()
    with Fail(s.db, read, mode, skip=0 if read[1] == "projects" else 1) as f:
        r = _post(s, good["questions"][0])
    assert f.hits and r.status_code == 503 and s.stored() == before, (f.hits, r.status_code, r.text[:200])
    assert s.listed() == good


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("read", NOTES_READS, ids=[r[0] for r in NOTES_READS])
def test_a_failed_slab_note_read_is_said_and_not_kept(read, mode):
    s = _answered()
    good, before = s.listed(), s.stored()
    server._DECK_BUILT.clear()
    with Fail(s.db, read, mode) as f:
        r = s.call("GET", "deck-height-questions")
    assert f.hits and r.status_code == 200, r.text[:200]
    words = " ".join(x["line"] for x in r.json()["no_slab"])
    assert "found no slab note" not in words and "just now" in words, words
    assert r.json()["questions"] == good["questions"] and s.stored() == before and not server._DECK_BUILT
    assert s.listed() == good


def test_differences_are_never_an_empty_list_when_they_could_not_be_worked_out():
    s = _answered()
    with patch.object(server, "_deck_inputs", side_effect=RuntimeError("x")):
        r = s.call("GET", "drawing-disagreements")
    assert r.status_code == 200 and "could not check for differences just now" in r.json()["slab_unread"], r.text
    assert r.json()["state"] == "unread" and r.json()["findings"] == []


@pytest.mark.parametrize("coll,drop", [(PAGES, "s204"), (ANSWERS, None)])
def test_a_short_read_is_a_failed_read(coll, drop):
    """fewer rows than a count of the same filter: the page list the build reads, the stored answers"""
    s = _answered()
    good, before = s.listed(), s.stored()
    server._DECK_BUILT.clear()
    col = s.db[coll]
    plain = col.find

    def short(flt=None, projection=None, *a, **k):
        cur = plain(flt, projection, *a, **k)
        if drop is None or "text_source" in (projection or {}):
            cur._docs = [d for d in cur._docs if drop and d["_id"] != drop]
        return cur
    col.find = short
    try:
        r = s.call("GET", "deck-height-questions")
    finally:
        col.find = plain
    assert r.status_code == 503 and s.stored() == before and not server._DECK_BUILT, r.text[:200]
    assert s.listed() == good


def test_the_search_callers_keep_their_behaviour():
    """not strict: a failed live-file read is still "no filter", a failed track read still hides nothing"""
    s = _answered()
    with patch.object(server, "db", s.db):
        with Fail(s.db, READS[9], "raise"):
            assert asyncio.run(server._live_plan_file_ids(s.pid)) is None
            assert asyncio.run(server._current_record_page_ids(s.pid, retrieval=True))
        with Fail(s.db, READS[11], "raise"):
            assert asyncio.run(server._current_record_page_ids(s.pid, retrieval=True))


def test_no_floor_is_ever_listed_as_already_worked_out():
    """the screen's "Already worked out" card is gone: resolve() has no such state, a person always confirms"""
    import inspect
    import re
    states = set(re.findall(r'out\("(\w+)"', inspect.getsource(dh.resolve)))
    assert states == {"propose", "confirmed", "decided", "corroborated", "picked", "conflict", "ask"}, states
    assert "state ==" not in inspect.getsource(dh.resolve).split("def out")[1].split("return r")[0]


# ── 2026-12-23, the last follow-ups ─────────────────────────────────────────
from lib import plan_disagree as pdis
from lib import plan_set_health as health
from lib import plan_wall_confirm as wc
from lib import plan_walls

HEALTH = health.COLLECTION


def _stored_finding(s):
    s.db[HEALTH].docs.append({"_id": ObjectId(), "project_id": s.pid, "kind": pdis.FINDING_KINDS[1], "key": "k1",
                              "sentence": "two sizes are printed", "places": []})


def test_a_slab_error_keeps_the_stored_disagreements_and_reaches_the_log(caplog):
    s = _answered()
    _stored_finding(s)
    with patch.object(pdis, "slab_findings", side_effect=KeyError("floors")):
        r = s.call("GET", "drawing-disagreements")
    assert r.status_code == 200, r.text[:200]
    body = r.json()
    assert [f["key"] for f in body["findings"]] == ["k1"] and body["count"] == 1 and body["state"] == "found", body
    assert body["slab_unread"] == server.SLAB_DIFF_UNREAD
    assert any(rec.levelname == "ERROR" and rec.exc_info and rec.exc_info[0] is KeyError for rec in caplog.records)
    assert s.call("GET", "drawing-disagreements").json()["slab_unread"] == ""


@pytest.mark.parametrize("mode", MODES + ("short",))
def test_the_stored_disagreements_are_read_whole_or_not_at_all(mode):
    s = _answered()
    _stored_finding(s)
    col = s.db[HEALTH]
    if mode == "short":
        plain = col.find

        def short(flt=None, projection=None, *a, **k):
            cur = plain(flt, projection, *a, **k)
            cur._docs = []
            return cur
        with patch.object(col, "find", short):
            r = s.call("GET", "drawing-disagreements")
    else:
        with Fail(s.db, ("health", HEALTH, "find", lambda f, p: True), mode) as f:
            r = s.call("GET", "drawing-disagreements")
        assert f.hits
    assert r.status_code == 503 and r.json()["detail"] == server.SLAB_DIFF_UNREAD, (r.status_code, r.text[:200])


def _many_files(s, n):
    s.db[FILES].docs.extend({"_id": ObjectId(), "project_id": s.pid, "name": f"{i}.pdf"} for i in range(n))


def test_a_set_past_the_cap_says_it_is_too_large():
    """never a cut read worded as a finding about the drawings, and nothing kept"""
    s = _answered()
    good, before = s.listed(), s.stored()
    q = good["questions"][0]
    server._DECK_BUILT.clear()
    n = len(s.db[FILES].docs)
    _many_files(s, 2001)
    for r in (s.call("GET", "deck-height-questions"), _post(s, q)):
        assert r.status_code == 503 and "too large to read in full" in r.json()["detail"], (r.status_code, r.text[:200])
        assert "full-height" not in r.text
    d = s.call("GET", "drawing-disagreements")
    assert d.status_code == 200 and "too large to read in full" in d.json()["slab_unread"], d.text[:200]
    assert not server._DECK_BUILT and s.stored() == before
    del s.db[FILES].docs[n:]
    assert s.listed() == good


class _Rows:
    def __init__(self, n):
        self.n = n

    async def count_documents(self, flt):
        return self.n

    def find(self, flt, projection=None):
        outer = self

        class C:
            async def to_list(_self, k):
                return [{}] * min(k, outer.n)
        return C()


def test_the_whole_read_tells_at_the_cap_from_past_it():
    assert len(asyncio.run(server._whole_read(_Rows(5), {}, None, 5))) == 5
    with pytest.raises(server.DeckReadFailed) as e:
        asyncio.run(server._whole_read(_Rows(6), {}, None, 5))
    assert "too large to read in full" in e.value.detail


WALL_READS = [("measured walls, counted", plan_walls.COLLECTION, "count_documents", lambda f, p: True),
              ("measured walls", plan_walls.COLLECTION, "find", lambda f, p: True),
              ("wall answers, counted", wc.COLLECTION, "count_documents", lambda f, p: True),
              ("wall answers", wc.COLLECTION, "find", lambda f, p: True)]


def _walls_measured(s):
    for level in ("3RD FLOOR PLAN", "THIRD FLOOR PLAN", "4TH FLOOR PLAN"):
        s.db[plan_walls.COLLECTION].docs.append({"_id": ObjectId(), "project_id": s.pid, "status": "typed", "sheet_title": level,
                                                 "payload": {"kind": "wall", "wall_type": "ZZ9"}})


@pytest.mark.parametrize("mode", MODES + ("short",))
@pytest.mark.parametrize("read", WALL_READS, ids=[r[0] for r in WALL_READS])
def test_a_failed_or_short_wall_read_hides_no_floor(read, mode):
    s = _answered()
    everyone = [x["floor"] for x in s.listed()["no_slab"]]
    assert everyone
    _walls_measured(s)
    assert len(s.listed()["no_slab"]) < len(everyone), "the measured walls rule a floor out"
    if mode == "short":
        col = s.db[read[1]]
        if read[2] == "count_documents":
            return                                       # a short count is not a short read
        plain = col.find

        def short(flt=None, projection=None, *a, **k):
            cur = plain(flt, projection, *a, **k)
            cur._docs = cur._docs[:-1]
            return cur
        if not col.docs:
            col.docs.append({"_id": ObjectId(), "project_id": s.pid, "question_id": "none"})
        with patch.object(col, "find", short):
            got = [x["floor"] for x in s.listed()["no_slab"]]
    else:
        with Fail(s.db, read, mode) as f:
            got = [x["floor"] for x in s.listed()["no_slab"]]
        assert f.hits, read[0]
    assert got == everyone, (got, everyone)


def test_wall_rows_read_again_have_the_slab_questions_made_again():
    """A wall type drawn to the slab may be told by the wall rows alone (server._deck_build): what was built before them
    is not served after them."""
    s = _answered()
    with patch.object(server, "db", s.db):
        before = asyncio.run(server._deck_fingerprint(s.pid))
        assert asyncio.run(server._deck_fingerprint(s.pid)) == before
        s.db[plan_walls.COLLECTION].docs.append({"_id": ObjectId(), "project_id": s.pid, "created_at": "2027-01-02",
                                                 "payload": {"kind": "wall_type"}})
        assert asyncio.run(server._deck_fingerprint(s.pid)) != before
