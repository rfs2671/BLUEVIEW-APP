"""One floor answer covers floors kept in two places (a tag's own list, a sheet's check): it is saved on every floor or on
none, whatever fails and wherever. And two people who open the list in the same second are never asked more than three
questions between them. Synthetic records only (the repo is public)."""
import asyncio
import copy
import random
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from pymongo.errors import DuplicateKeyError

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import test_a_person_confirms_what_the_drawing_read_cannot_settle as T  # noqa: E402
import server  # noqa: E402
import spot_post  # noqa: E402
from lib import plan_sheet_check as sc  # noqa: E402
from lib import plan_spot_questions as psq  # noqa: E402

LEVELS = (1, 3, 2)          # floors 1 and 3 wait on their sheet's check, floor 2 on the D36 group (and its sheet's check)


def _check(level):
    sheet, title, _n = T.FLOORS[level]
    item = sc.health_item(sheet, "filed", title, [], [{"x": 100.0 * level, "y": 100.0, "mark": "F1", "noun": "door"}],
                          {t: T.FAMILY for t in T.TAGS}, (T.FAMILY,), {}, ())
    return item, sc.build(T.PID, item, T._page(level), None, now=T.NOW, company_id=T.CID)


class Shaky:
    """The fake collection, with one chosen write going wrong: `fail(filter, update)` -> None | "moved" | an exception"""
    def __init__(self, inner, fail):
        self._i, self._f = inner, fail

    def __getattr__(self, name):
        return getattr(self._i, name)

    async def update_one(self, flt, upd, *a, **k):
        got = self._f(flt, upd)
        if isinstance(got, BaseException):
            raise got
        if got == "moved":                      # somebody else saved an answer in between
            next(d for d in self._i.docs if d["_id"] == flt["_id"])["updated_at"] = f"moved-{id(upd)}"
        return await self._i.update_one(flt, upd, *a, **k)


class World:
    def __init__(self):
        built = [_check(lv) for lv in LEVELS]
        (g,) = T._groups({(2, "D36")})
        self.group = T._answer_all(g, ["yes", "no", "yes", "yes", "yes"])
        self.group["completeness"] = None
        self.db, self.page_ids = T._evidence(groups=[self.group], health=[i for i, _d in built] + [T._health(2, "D36", 9, 14)])
        self.db[sc.COLLECTION].docs += [d for _i, d in built]
        self.checks = {lv: d["_id"] for lv, (_i, d) in zip(LEVELS, built)}
        self.pages = {("filed", T.FLOORS[lv][0]): T._page(lv) for lv in T.FLOORS}
        self.said = []

    def run(self, coro_fn):
        async def current(_pid):
            return psq.refusal_items([T._health(2, "D36", 9, 14)]), self.pages, {}

        async def audit(*a, **k):
            self.said.append(a)

        async def now_pages(_pid, **_how):
            return [("filed", list(self.pages.values()))], {}

        async def none_(*a, **k):
            return {}
        with patch.object(server, "db", self.db), patch.object(server, "_glyph_page_ids", self.page_ids), \
                patch.object(server, "_spot_current_items", current), patch.object(server, "audit_log", audit), \
                patch.object(server, "_spot_blockers", T._no_blockers), patch.object(server, "_glyph_pages", now_pages), \
                patch.object(server, "_spot_no_clashes", none_):
            return asyncio.run(coro_fn())

    def floors(self):
        qs = self.run(lambda: server.list_spot_questions(T.PID, current_user=T.MARIA))["questions"]
        return [q for q in qs if q["kind"] in ("complete", "complete_group") and q["answer"] is None]

    def say_yes(self, q):
        body = server.SpotAnswerMany(shown=q["shown"], members=[
            {"group_id": m["group_id"], "spot_id": m["spot_id"], "seen": m["seen"], "verdict": q["verdicts"]["yes"]}
            for m in q["members"]])
        return self.run(lambda: server.answer_spot_questions_many(T.PID, body, current_user=T.MARIA))

    def stored(self):
        return {c: copy.deepcopy(self.db[c].docs) for c in (sc.COLLECTION, psq.COLLECTION)}

    def answers(self):
        return ({lv: sc.floor_answer(next(d for d in self.db[sc.COLLECTION].docs if d["_id"] == i)) for lv, i in self.checks.items()},
                (self.db[psq.COLLECTION].docs[0].get("completeness") or {}).get("answer"))


def test_the_one_floor_question_is_saved_on_every_floor():
    w = World()
    (q,) = w.floors()
    assert {m["group_id"] for m in q["members"]} == {w.checks[1], w.checks[3], w.group["_id"]}
    w.say_yes(q)
    assert w.answers() == ({1: "yes", 3: "yes", 2: "yes"}, "yes") and not w.floors()
    assert len(w.said) == 3


FAILS = {
    # which document's write goes wrong, and how
    "someone answered the first sheet": (1, "moved"), "someone answered the second sheet": (3, "moved"),
    "someone answered the group": ("group", "moved"),
    "the first sheet is not written": (1, RuntimeError("db")), "the second sheet is not written": (3, RuntimeError("db")),
    "the group is not written": ("group", RuntimeError("db")),
    "the look of the group's own sheet is not written": (2, RuntimeError("db")),
    "the call is cut off": ("group", asyncio.CancelledError()),
}


@pytest.mark.parametrize("case", sorted(FAILS))
def test_an_answer_that_cannot_be_saved_everywhere_is_saved_nowhere(case):
    who, how = FAILS[case]
    w = World()
    (q,) = w.floors()
    before = w.stored()
    victim = w.group["_id"] if who == "group" else w.checks[who]
    hit = []

    def fail(flt, upd):
        new = upd["$set"].get("completeness")
        if flt["_id"] == victim and new and new.get("answer") == "yes":        # the answer itself, not the putting back
            hit.append(1)
            return how
    real = dict(w.db._c)
    for c in (sc.COLLECTION, psq.COLLECTION):
        w.db._c[c] = Shaky(real[c], fail)
    with pytest.raises(HTTPException if how == "moved" else type(how)) as e:
        w.say_yes(q)
    assert hit and (how != "moved" or e.value.status_code == 409)
    w.db._c.update(real)
    after = w.stored()
    for docs in (before, after):                    # the stamp somebody else left is theirs
        for d in docs[sc.COLLECTION] + docs[psq.COLLECTION]:
            if how == "moved" and d["_id"] == victim:
                d.pop("updated_at")
    assert after == before and not w.said, case
    (again,) = w.floors()                           # the same one question, and it can be answered now
    assert again["shown"] == q["shown"]
    w.say_yes(again)
    assert w.answers() == ({1: "yes", 3: "yes", 2: "yes"}, "yes")


def test_when_even_putting_back_fails_only_what_was_not_saved_is_asked_again():
    """the database goes away in the middle: what was saved is what the person said, the rest is open and asked"""
    w = World()
    (q,) = w.floors()
    real, down = dict(w.db._c), []

    def fail(flt, upd):
        if down or flt["_id"] == w.group["_id"]:
            down.append(1)
            return RuntimeError("db gone")
    for c in (sc.COLLECTION, psq.COLLECTION):
        w.db._c[c] = Shaky(real[c], fail)
    with pytest.raises(RuntimeError):
        w.say_yes(q)
    w.db._c.update(real)
    assert w.answers() == ({1: "yes", 3: "yes", 2: None}, None)
    (left,) = w.floors()
    assert left["group_id"] == w.group["_id"]


# ── two people at once ──────────────────────────────────────────────────────────────────────────────────────────────────

class Slow:
    """The fake ledger as a real server holds it: `_id` is unique, and another request may run between any two calls."""
    def __init__(self, inner, rng):
        self._i, self._r = inner, rng

    def __getattr__(self, name):
        return getattr(self._i, name)

    async def _wait(self):
        for _ in range(self._r.randint(0, 3)):
            await asyncio.sleep(0)

    async def find_one(self, *a, **k):
        await self._wait()
        got = await self._i.find_one(*a, **k)
        await self._wait()
        return got

    async def insert_one(self, doc, **k):
        await self._wait()
        if any(d["_id"] == doc["_id"] for d in self._i.docs):
            raise DuplicateKeyError("dup")
        return await self._i.insert_one(doc, **k)

    async def update_one(self, *a, **k):
        await self._wait()
        return await self._i.update_one(*a, **k)


def _spot(i):
    return {"kind": "spot", "group_id": f"g{i}", "spot_id": f"s{i}", "answer": None}


@pytest.mark.parametrize("seed", range(40))
def test_people_opening_the_list_together_are_asked_at_most_three_between_them(seed):
    """each person's list was read at another moment, so the open places differ; every choice shown is one written down"""
    rng = random.Random(seed)
    db = T.AsyncFakeDB()
    if rng.random() < 0.5:
        db[sc.BUDGET].docs.append({"_id": "L", "project_id": T.PID, "chosen": [["g0/s0"]][:rng.randint(0, 1)]})
    db._c[sc.BUDGET] = Slow(db[sc.BUDGET], rng)
    lists = [[_spot(i) for i in rng.sample(range(9), rng.randint(1, 7))] for _ in range(rng.randint(2, 4))]

    async def go():
        return await asyncio.gather(*[server._spot_within_cap(T.PID, qs, {"filed": "L"}, lambda g: "filed") for qs in lists])
    with patch.object(server, "db", db):
        got = asyncio.run(go())
    (ledger,) = db._c[sc.BUDGET].docs
    written = {s for slot in ledger["chosen"] for s in slot}
    shown = {f"{q['group_id']}/{q['spot_id']}" for kept, _left in got for q in kept}
    assert len(ledger["chosen"]) <= 3 and shown <= written, (shown, ledger)
    for qs, (kept, left) in zip(lists, got):
        assert len(kept) + len(left) == len(qs), "a question left the list without being named"


def test_a_ledger_that_never_stops_moving_shows_only_what_is_written_down():
    db = T.AsyncFakeDB()
    db[sc.BUDGET].docs.append({"_id": "L", "project_id": T.PID, "chosen": [["g0/s0"]]})

    async def never(flt, upd, *a, **k):
        return type("R", (), {"matched_count": 0})()
    db[sc.BUDGET].update_one = never
    with patch.object(server, "db", db):
        kept, left = asyncio.run(server._spot_within_cap(T.PID, [_spot(0), _spot(1)], {"filed": "L"}, lambda g: "filed"))
    assert [q["group_id"] for q in kept] == ["g0"] and [q["group_id"] for q in left] == ["g1"]


def test_an_answer_given_while_another_person_taps_the_floor_is_kept():
    w = World()
    cid, moved = w.checks[1], []
    doc = next(d for d in w.db[sc.COLLECTION].docs if d["_id"] == cid)
    doc["places"] = [{"id": "p1", "x": 10.0, "y": 10.0, "families": [T.FAMILY], "plain": False}]

    class Pg:
        width, height = 1000, 800

        def close(self):
            doc["places"][0]["answer"] = "no"               # answered while the drawing was open
            doc["updated_at"] = "later"
            moved.append(1)

    async def pdf(*a, **k):
        return "x"
    body = server.SpotMissing(group_id=cid, taps=[{"x": 0.5, "y": 0.5}], seen=spot_post.circled(w.db, cid, "complete", ""))
    with patch("lib.plan_page.open_page", lambda *a, **k: Pg()), patch.object(server, "_spot_pdf", pdf):
        assert w.run(lambda: server.tap_missing_tags(T.PID, body, current_user=T.MARIA)) == {"added": 1, "reopened": 0, "already": 0}
    now = next(d for d in w.db[sc.COLLECTION].docs if d["_id"] == cid)["places"]
    assert moved and [p.get("answer") for p in now] == ["no", None] and now[1]["tapped"] is True
