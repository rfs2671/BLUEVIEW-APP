"""An answer to "Are C01 and C02 door tags?" belongs to each MARK it showed, in its outline, with the places the person saw. Whatever
comes later (a floor added, taken out or renamed, a second outline, another trade's sheet, a second person) it is in effect or named
with the reason why not, and no place is counted that nobody saw while something speaks against a door there. Made-up drawings only."""
import copy
import random
import re
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import test_a_mark_in_a_door_tags_outline_is_a_door_only_when_proven as M  # noqa: E402
from lib import plan_mark_questions as mq  # noqa: E402
from lib import plan_openings as op  # noqa: E402

O, L, T, SCHEDULE = M.O, M.L, M.T, M.SCHEDULE
YES, NO, NOT_SURE = "these_are_tags", "these_are_not_tags", "not_sure"


def _two(*marks, doors=True):
    """a floor whose D3 stands in pills and in diamonds, each at its door, and `marks` [(mark, outline)] below them"""
    ws, dr, reads = [], [], []
    for r, kind in enumerate(("pill", "diamond")):
        for i in range(4):
            x, y = 100 + 80 * i, 100 + 150 * r
            ws.append(O.mark_word("D3", x, y))
            dr += [M._outline(kind, x, y)] + M._door(x, y)
            reads.append({"x": x, "y": y})
    for i, (m, kind) in enumerate(marks):
        ws.append(O.mark_word(m, 100 + 80 * i, 400))
        dr += [M._outline(kind, 100 + 80 * i, 400)] + (M._door(100 + 80 * i, 400) if doors else [])
    return O.page(ws, dr), {"census": {"D3": {"read_at": reads}}, "legend": []}


def _reads(w, plans, others=None, **more):
    """the set is read anew"""
    docs = w.db["plan_set_health"].docs
    docs[:] = [h for h in docs if h.get("kind") != mq.UNLISTED or not h.get(op.FOUND_BY_SHAPE)] + M._read(plans, dict(SCHEDULE, **(others or {})), **more)


def _answered(marks=("C01", "C02"), verdict=YES, doors=1):
    w = M._world(marks, [doors] * len(marks))
    w.answer(M._qs(w)[0], verdict)
    return w, {"A-101.00": M._plan("pill", list(marks), [doors] * len(marks))}


def _n(w, tag):
    return [n for n, _s, _m in M._checks(w, tag, "Building")]


def _why(w, tag):
    return " ".join([str(ln.check) for ln in M._lines(w, tag)] + [str(ln.reason) for ln in M._lines(w, tag)])


def test_one_answer_is_kept_for_each_mark_it_showed():
    w, _base = _answered()
    a, b = w.db["plan_width_answers"].docs
    assert [a["mark"], b["mark"]] == ["C01", "C02"] and a["answer"] == b["answer"] == "yes" and a["_id"] != b["_id"]
    for d in (a, b):
        assert d["track"] == "filed" and d["noun"] == "door" and len(d["drawn_in"]) == 1 and d["answered_by_name"] == "Maria Lopez" and d["answered_at"]
        assert [p["sheet"] for p in d["places"]] == ["A-101.00"]


def test_a_later_answer_replaces_only_the_marks_its_own_card_shows():
    w, base = _answered()
    _reads(w, {"A-102.00": M._plan("pill", ["C02"], [1])})                  # the first floor is taken out
    card, = M._cards(w)
    assert (card["question"], card["answer"]) == ("Is C02 a door tag?", "yes")
    w.answer(card, NO)
    assert "C01 on sheet A-101.00 is a door tag; now no sheet in use has it" in _why(w, "C01")      # not dropped in silence meanwhile
    _reads(w, {**base, "A-102.00": M._plan("pill", ["C02"], [1])})
    assert _n(w, "C01") == [1] and _n(w, "C02") == [] and "said it is not a door tag" in _why(w, "C02") and M._qs(w) == []


def test_the_same_mark_in_a_second_outline_is_a_second_question_even_on_one_sheet():
    w = L._world()
    base = {"A-101.00": _two(("C01", "pill"), ("C02", "pill"))}
    _reads(w, base)
    w.answer(M._qs(w)[0], YES)
    _reads(w, {**base, "A-102.00": _two(("C01", "pill"), ("C01", "diamond"))})
    q, = M._qs(w)
    assert (q["question"], q["count"], q["places"][0]["box"][0] > 150) == ("Is C01 a door tag?", 1, True)      # the diamond
    (n, said, least), = M._checks(w, "C01", "Building")
    assert n == 2 and least and "C01 in another outline on sheet A-102.00 waits for an answer" in said
    for verdict in (NOT_SURE, NO):
        w.answer(M._qs(w)[0], verdict)
        assert _n(w, "C01") == [2] and _n(w, "C02") == [1], verdict
    assert "C01 in another outline on sheet A-102.00 is not in the number: Maria Lopez" in _why(w, "C01") and M._qs(w) == []


def test_a_new_place_with_a_doubt_is_asked_and_the_answered_ones_stay_counted():
    w, base = _answered()
    more = {**base, "A-102.00": M._plan("pill", ["C01", "C01"], [1, 0])}
    _reads(w, more)
    q, = M._qs(w)
    assert (q["question"], q["count"]) == ("Is C01 a door tag?", 1) and "said C01 on sheet A-101.00 is a door tag" in q["help"]
    assert "What is counted of C01 already stays either way." in q["finishes"]
    (n, said, least), = M._checks(w, "C01", "Building")
    assert n == 2 and least and "1 more C01 on sheet A-102.00 waits for an answer, no door or window of its own is drawn at it" in said
    assert "waits for an answer" in M._page(w)
    w.answer(q, NO)                                                             # it was asked about the new place alone
    (n, said, least), = M._checks(w, "C01", "Building")
    assert (n, least) == (2, True) and "only the plans say it" in said and "C01 on sheet A-102.00 is not in the number: Maria Lopez on " in said
    # (the No is about a place with no door drawn: what is drawn at its door on another floor is counted on, and only that)
    _reads(w, {**more, "A-104.00": M._plan("pill", ["C01", "C01"], [1, 0])})
    assert [(q["where"], q["count"]) for q in M._qs(w)] == [("One place, on sheet A-104.00.", 1)] and _n(w, "C01") == [3]


def test_a_no_at_a_good_door_stops_the_yes_from_being_carried_further():
    w, base = _answered(("C01",))
    base["A-102.00"] = M._plan("pill", ["C01"], [1])
    _reads(w, base)
    carried = next(q for q in M._cards(w) if "A-102.00" in q["where"])
    w.answer(carried, NO)
    assert _n(w, "C01") == [1] and M._qs(w) == []
    _reads(w, {**base, "A-104.00": M._plan("pill", ["C01"], [1])})
    q, = M._qs(w)
    assert q["where"] == "One place, on sheet A-104.00." and _n(w, "C01") == [1] and "said C01 on sheet A-102.00 is not a door tag" in q["help"]


@pytest.mark.parametrize("doors, others, more", [
    (0, {}, {}), (1, {"S-101": ("COLUMN PLAN", "C5 W12X40")}, {}), (1, {}, {"schedules": [{"name": "COLUMN SCHEDULE", "sheet_number": "S-101", "rows": [["C5", "W12X40"]]}]})])
def test_another_number_is_carried_only_without_any_doubt(doors, others, more):
    others = {s: M._text(*lines) for s, lines in others.items()}
    new = {"A-102.00": M._plan("pill", ["C5"], [doors])}
    fresh = L._world()
    _reads(fresh, new, others, **more)
    w, base = _answered()
    _reads(w, {**base, **new}, others, **more)
    assert _n(w, "C5") == [] and _n(w, "C01") == [1] and [q["question"] for q in M._qs(w)] == [q["question"] for q in M._qs(fresh)]
    assert M._reason(w, "C5") == M._reason(fresh, "C5") != set()


def test_one_doubtful_place_of_another_number_keeps_all_of_it_waiting():
    w, base = _answered()
    _reads(w, {**base, "A-102.00": M._plan("pill", ["C07", "C07"], [1, 0])})
    assert [q["count"] for q in M._qs(w)] == [2] and _n(w, "C07") == []


def test_a_yes_on_a_sheet_whose_floor_is_not_known_takes_nothing_from_the_other_floors():
    w, base = _answered(("C01",))
    _reads(w, {**base, "A-103.00": M._plan("pill", ["C01"], [1])})
    (n, said, least), = M._checks(w, "C01", "Building")
    assert n == 1 and least and "at least this many: 1 C01 on sheet A-103.00, the floor of which is not known" in said
    assert "the floor of which is not known" in M._page(w)
    _reads(w, {"A-103.00": M._plan("pill", ["C01"], [1])})
    assert _n(w, "C01") == [] and "is a door tag; it is not counted: 1 C01 on sheet A-103.00, the floor of which is not known" in _why(w, "C01")
    assert "the floor of which is not known" in M._page(w)


def test_a_kind_with_a_yes_and_a_no_carries_neither_to_another_number():
    w, base = _answered()
    _reads(w, {"A-102.00": M._plan("pill", ["C02"], [1])})
    w.answer(M._cards(w)[0], NO)
    _reads(w, {**base, "A-104.00": M._plan("pill", ["C07"], [1])})
    assert [q["question"] for q in M._qs(w)] == ["Is C07 a door tag?"] and _n(w, "C01") == [1]


def test_a_renamed_page_is_the_page_the_person_saw_and_another_page_under_its_old_number_is_not():
    w = L._world()
    plan, other = M._plan("pill", ["C01"], [0]), M._plan("pill", ["C01"], [0])
    _reads(w, {"A-101.00": plan}, page_of={"A-101.00": ("h1", 1)})
    w.answer(M._qs(w)[0], YES)
    _reads(w, {"A-102.00": plan}, page_of={"A-102.00": ("h1", 1)})
    assert _n(w, "C01") == [1] and M._qs(w) == []                            # with the same doubt the person was shown
    _reads(w, {"A-101.00": other, "A-102.00": plan}, page_of={"A-101.00": ("h1", 2), "A-102.00": ("h1", 1)})
    assert _n(w, "C01") == [1] and [q["where"] for q in M._qs(w)] == ["One place, on sheet A-101.00."]


@pytest.mark.parametrize("verdict, said", [(YES, "is a door tag"), (NO, "is not a door tag")])
def test_an_answer_the_drawings_took_the_ground_from_is_named(verdict, said):
    w, _base = _answered(verdict=verdict)
    _reads(w, {"A-101.00": M._plan("pill", ["C01", "C02"], [1, 1])}, {"A-900": M._text("DOOR SCHEDULE", "D1 36", "C01 36")})
    reason = _why(w, "C01")
    assert f"said C01 on sheet A-101.00 {said}; now a row of the DOOR SCHEDULE on sheet A-900 that was not read may list it, please look again" in reason
    assert f"said C01 on sheet A-101.00 {said}; now " in M._page(w)
    _reads(w, {"A-101.00": M._plan("diamond", ["C01", "C02"], [1, 1])})
    assert f"said C01 on sheet A-101.00 {said}; now it stands in another outline on sheet A-101.00, please look again" in _why(w, "C01")


def test_an_answer_of_the_older_form_is_no_error():
    w = M._world()
    q, = M._qs(w)
    w.db["plan_width_answers"].docs.append({"_id": q["group_id"], "project_id": T.PID, "answer": "yes", "answered_by_name": "X", "answered_at": "2026-12-30T10:00:00",
                                            "asked": {"kind": ["filed", "door", "C"], "marks": ["C01"], "sheets": [["C01", "A-101.00"]]}})
    q, = M._qs(w)
    w.answer(q, YES)
    assert _n(w, "C01") == [2]


def test_two_people_cannot_both_answer_the_same_card():
    w = M._world()
    q, = M._qs(w)
    w.answer(q, YES)
    with pytest.raises(Exception) as e:
        w.answer(q, NO)
    assert getattr(e.value, "status_code", None) == 409 and _n(w, "C01") == [2]


def test_of_two_people_at_once_each_mark_has_one_answer_and_the_second_is_told_which_of_theirs_is_stored():
    from fastapi import HTTPException
    w = M._world(("C01", "C02", "C04"), (1, 1, 1))
    q, = M._qs(w)
    S, col, steps = L.C.server, w.db["plan_width_answers"], []
    ann = {"id": "ann", "full_name": "Ann Lee", "role": "admin"}
    answers = lambda: {d["_id"]: d for d in col.docs}                                          # noqa: E731
    bob = [dict(r, _id=r["_id"]) for r in mq.docs_of(T.PID, q, {"project_id": T.PID, "answer": "no", "answered_by": "bob", "answered_by_name": "Bob Roe",
                                                                 "answered_at": "2026-12-31T00:00:00+00:00"}, answers(), prefix="wq-") if r["mark"] == "C02"]
    many, one = col.insert_many, col.insert_one

    async def in_that_moment(docs, **kw):               # Bob's answer to one of them is written between Ann's look and her answer
        steps.append(len(docs))
        for r in bob:
            await one(dict(r))
        return await many(docs, **kw)
    col.insert_many = in_that_moment
    with pytest.raises(HTTPException) as e:
        w.run(lambda: S._width_write_answer(T.PID, q["group_id"], q["spot_id"], S.SpotAnswer(verdict=YES, shown=q["shown"], seen=q["seen"]), ann))
    assert e.value.status_code == 409 and steps == [3]                                          # (one step for all of them)
    assert {d["mark"]: d["answered_by"] for d in col.docs} == {"C01": "ann", "C02": "bob", "C04": "ann"}
    told = e.value.detail["message"]                                                           # (the form the screen shows word for word)
    assert "Your answer is stored for C01 and C04. C02 was answered by someone else" in told


def _held(w):
    """{the id of a card: what it holds}"""
    out = {}
    for c in M._cards(w):
        out.setdefault(c["group_id"], []).append(sorted((p["sheet"], p["mark"], tuple(p["box"])) for p in c["places"]))
    return out


def test_no_two_cards_have_one_id_and_a_card_answered_as_it_stands_keeps_its_own():
    w, base = _answered(("C01",))
    base["A-102.00"] = M._plan("pill", ["C01"], [1])
    _reads(w, dict(base, **{"A-104.00": M._plan("pill", ["C01"], [1])}))                        # (seen on one floor, carried to two)
    two = dict(base)
    two.pop("A-101.00")
    _reads(w, two)
    q, = [c for c in M._cards(w) if c["answer"]]
    w.answer(q, YES)                                                                           # ... and said again of a floor it was carried to
    assert [c["group_id"] for c in M._cards(w)] == [q["group_id"]]
    _reads(w, dict(base, **{"A-104.00": M._plan("pill", ["C01"], [1])}))
    got = _held(w)
    assert len(got) == len(M._cards(w)) > 1 and all(len(v) == 1 for v in got.values())
    # one answer to a card of two outlines' places is two cards where each is seen again
    w = M._world(("C01", "C02"), (1, 1))
    q, = M._qs(w)
    w.answer(q, YES)
    a, b = [h for h in w.db["plan_set_health"].docs if h.get("kind") == mq.UNLISTED and h.get("held")]
    a["subject"], b["subject"] = "C01", "K01"
    assert len(_held(w)) == len(M._cards(w))


# ── the outline of the other kind's tags ──
def _set(read, shared, extra=()):
    """the doors' and the windows' tags of a floor, of which only `read`'s schedule was read; the other kind is told by its own tags"""
    other = {"door": "window", "window": "door"}[read]
    fams = {f"{read.upper()} SCHEDULE": {"kind": read, "sheet": "A-900", "tags": ["D1", "D3"] if read == "door" else ["W1", "W3"]}}
    listed, told = ("D3", "W-1") if read == "door" else ("W3", "D-1")
    ws, dr, reads = [], [], []
    for i in range(4):
        x = 100 + 80 * i
        ws.append(O.mark_word(listed, x, 100))
        dr += [M._outline("pill", x, 100)] + M._door(x, 100)
        reads.append({"x": x, "y": 100})
    for i, (m, kind) in enumerate([(told, "pill" if shared else "diamond")] * 2 + list(extra)):
        ws.append(O.mark_word(m, 100 + 80 * i, 300))
        dr += [M._outline(kind, 100 + 80 * i, 300)] + M._door(100 + 80 * i, 300)
    pg, said = O.page(ws, dr), {}
    op.sheet_checks([("A-101.00", "1", pg, {"census": {listed: {"read_at": reads}}, "legend": []})], fams, "filed", None, None, said)
    row = {"file_id": "f", "page_number": 1, "sheet_number": "A-101.00"}
    health = [{"kind": mq.UNLISTED, "record_type": "set_health", "sheet": "A-101.00", "subject": m, "track": "filed", op.FOUND_BY_SHAPE: True, "detail": "x",
               **op._by_shape(m, f, row, fams), "family": f["family"]} for m, f in sorted(said.get("A-101.00", {}).items())]
    found = {h["subject"] for h in health}
    health.append({"kind": "tags_counted_from_plans", "sheet": "A-101.00", "subject": told, "track": "filed", "class": "mark", "kind_of": other, "count": 2, "counted": True,
                   "detail": f"no {other} schedule was read: size not shown"})
    pages = {"A-101.00": pg, "A-900": M._text(f"{read.upper()} SCHEDULE", f"{listed} 36")}
    op.on_its_schedule(health, fams, [dict(row, sheet_number=s, page_number=s) for s in pages], lambda p: pages[p["sheet_number"]])
    return told, found, health


@pytest.mark.parametrize("read", ["door", "window"])
@pytest.mark.parametrize("shared", [True, False])
def test_a_mark_counted_as_the_other_kind_is_never_one_this_kinds_schedule_leaves_out(read, shared):
    told, found, health = _set(read, shared)
    assert (told in found) == shared                                        # (the outline alone takes it for this kind's)
    assert [h["subject"] for h in health] == [told] and health[0]["counted"] and M._questions(health) == []


@pytest.mark.parametrize("read", ["door", "window"])
def test_the_other_kinds_count_speaks_for_its_own_sheet_and_set_alone(read, monkeypatch):
    was, before = op._of_the_other_kind, []
    monkeypatch.setattr(op, "_of_the_other_kind", lambda h, f: (before.append(copy.deepcopy((h, f))), was(h, f)))
    told, _found, _health = _set(read, True)
    monkeypatch.undo()
    for there in ({"sheet": "A-102.00"}, {"track": "construction"}):
        health, fams = copy.deepcopy(before[0])
        mine, = [h for h in health if h["kind"] == mq.UNLISTED]
        health.append(dict(copy.deepcopy(mine), **there))
        was(health, fams)
        left, = [h for h in health if h["kind"] == mq.UNLISTED]
        assert left["subject"] == told and all(left[k] == v for k, v in there.items()), there
        assert not left.get("held") and left["no_schedule_read"] == {"door": "window", "window": "door"}[read]      # (said, never silence)


@pytest.mark.parametrize("read, other", [("door", "window"), ("window", "door")])
def test_an_outline_both_kinds_share_says_nothing_of_a_marks_kind_where_one_schedule_was_not_read(read, other):
    _t, _f, health = _set(read, True, [("K05", "pill")])
    h, = [h for h in health if h["subject"] == "K05"]
    assert M._questions(health) == [] and not h.get("held") and h["no_schedule_read"] == other and f"no {other} schedule was read" in h["detail"]
    # ... it has its line, with that sentence
    w = L._world()
    w.db["plan_set_health"].docs += [dict(h, project_id=T.PID)]
    r, = M._reason(w, "K05")
    assert f"no {other} schedule was read" in r and "not counted" in r and f"no {other} schedule was read" in M._page(w)
    # where they have an outline each, the mark's outline says which kind to ask about
    _t, _f, health = _set(read, False, [("K05", "pill")])
    assert M._asked(health) == [f"Is K05 a {read} tag?"]


# ── long sequences ──
SHAPES = [{"corners": [60.0, 120.0, 60.0, 120.0], "long": 22.0, "short": 16.0, "fill": 0.5, "sym": 1.0}, {"corners": [], "long": 24.0, "short": 12.0, "fill": 0.9, "sym": 1.0}]


class _Set:
    """made-up sheets as the reading leaves them, the answers given, and what a careful clerk would have written down beside them"""

    def __init__(self, r):
        self.r, self.pages, self.gone, self.fan, self.answers, self.noes = r, {}, {}, set(), {}, []
        self.n = self.clock = 0
        self.log = []                               # [(marks in their outline, the places shown, verdict, who, was it only for new places)]
        for _ in range(2):
            self.add()

    def add(self):
        self.n += 1
        spots = [{"mark": self.r.choice(["C01", "C02", "C07", "K1"]), "in": int(self.r.random() < 0.25), "x": 100.0 + 60 * i, "door": self.r.random() < 0.75}
                 for i in range(self.r.randint(1, 5))]
        self.pages[f"A-{100 + self.n}"] = {"id": self.n, "spots": spots}

    def rename(self):
        s = self.r.choice(sorted(self.pages))
        self.n += 1
        self.pages[f"A-{100 + self.n}"] = self.pages.pop(s)

    def items(self):
        out = []
        for s, page in sorted(self.pages.items()):
            for m in sorted({p["mark"] for p in page["spots"]}):
                mine = [p for p in page["spots"] if p["mark"] == m]
                used = sorted({p["in"] for p in mine})
                thing = f"sheet M-600 prints {m} too" if m in self.fan else None
                out.append({"kind": mq.UNLISTED, "record_type": "set_health", "sheet": s, "subject": m, "track": "filed", "family": "DOOR SCHEDULE",
                            "held": {"count": len(mine), "size": None, "file_hash": f"h{page['id']}", "page_number": 1, "places": [
                                {"x": p["x"], "y": 50.0, "box": [p["x"] - 9, 41.0, p["x"] + 9, 59.0], **({"door": True} if p["door"] else {}),
                                 **({"in": used.index(p["in"])} if len(used) > 1 else {})} for p in mine]},
                            "drawn_in": [SHAPES[i] for i in used], "door_drawn": all(p["door"] for p in mine), "elsewhere": thing, **(
                                {"another_thing": thing} if thing and m == "K1" else {"is_it_a_door": True}),
                            "unlisted_why": None if all(p["door"] for p in mine) else "no door or window of its own is drawn at some of them"})
        checks = [{"sheet_number": s, "track": "filed", "places": [
            {"answer": "no", "words": n["mark"], "x": n["x"], "y": 50.0, "families": ["DOOR SCHEDULE"], "answered_by_name": n["who"], "answered_at": n["at"]}
            for n in self.noes if n["page"] == page["id"]]} for s, page in {**self.gone, **self.pages}.items()]      # (what was said of a sheet is kept)
        return mq.no_at_a_place(out, checks)

    def places(self):
        """{(page, x): (mark, outline, does anything speak against it)}"""
        return {(g["id"], p["x"]): (p["mark"], p["in"], not p["door"] or p["mark"] in self.fan) for g in self.pages.values() for p in g["spots"]}

    def now(self):
        """({place: "counted" | "waits" | "out"}, the records)"""
        recs = mq.apply("p", self.items(), self.answers, prefix="wq-")
        state = {k: "out" for k in self.places()}
        for h in recs:
            got = h.get("proven") or h.get("held")
            for p in (got or {}).get("places") or ():
                k = (int(got["file_hash"][1:]), p["x"])
                assert state[k] == "out", "one place in two items"
                state[k] = "counted" if h.get("proven") else "waits"
            assert not got or got["count"] == len(got["places"]) > 0
        return state, recs

    def tick(self):
        self.clock += 1
        return f"2026-12-{1 + self.clock // 1400:02d}T{self.clock // 60 % 24:02d}:{self.clock % 60:02d}:00+00:00"

    def answer(self, q, verdict, who):
        said = {"answer": verdict, "answered_by_name": who, "answered_by": who, "answered_at": self.tick()}
        rows = mq.docs_of("p", q, said, self.answers, prefix="wq-")
        assert not {d["_id"] for d in rows} & set(self.answers) and {d["mark"] for d in rows} == set(q["asked"]["marks"])
        self.answers.update({d["_id"]: d for d in rows})
        for d in rows:
            shown = {(int(p["file_hash"][1:]), (p["box"][0] + p["box"][2]) / 2) for p in d["places"]}
            self.log.append((d["mark"], next(self.places()[k][1] for k in shown), shown, verdict, who, d["here"]))


@pytest.mark.parametrize("seed", range(150))
def test_after_every_step_each_answer_is_in_effect_or_named_and_nothing_unseen_is_counted_in_doubt(seed):
    r = random.Random(seed)
    w = _Set(r)
    for step in range(22):
        what = r.choices(["answer", "add", "remove", "rename", "fan", "no"], [9, 2, 1, 2, 1, 1])[0]
        before, _recs = w.now()
        was, card = w.places(), None
        if what == "answer":
            cards = mq.every("p", w.items(), w.answers, prefix="wq-")
            if cards:
                card, verdict = r.choice(cards), r.choices(["yes", "no", "not_sure"], [5, 3, 1])[0]
                w.answer(card, verdict, r.choice(["Maria", "Tom"]))
        elif what == "add" or not w.pages:
            w.add()
        elif what == "remove" and len(w.pages) > 1:
            s = r.choice(sorted(w.pages))
            w.gone[s] = w.pages.pop(s)
        elif what == "rename":
            w.rename()
        elif what == "fan":
            w.fan ^= {r.choice(["C01", "C02", "K1"])}
        elif what == "no":
            (page, x), (m, k, _d) = r.choice(sorted(w.places().items()))
            w.noes.append({"page": page, "x": x, "mark": m, "who": "Ann", "at": w.tick()})
            w.log.append((m, k, {(page, x)}, "no", "Ann", False))
        state, recs = w.now()
        there, at = w.places(), f"seed {seed} step {step} {what}"
        said = " | ".join(str(v) for h in recs for v in (h.get("said"), h.get("said_no"), h.get("said_before"), (h.get("proven") or {}).get("said")) if v)
        for k, (m, outline, doubt) in there.items():
            shown = [e for e in w.log if e[0] == m and e[1] == outline and k in e[2]]
            if state[k] == "counted":
                # COUNTED ONLY BY A YES: of a person who saw it, else where nothing speaks against it
                assert any(e[3] == "yes" and e[0][0] == m[0] and e[1] == outline for e in w.log), at
                assert shown and shown[-1][3] == "yes" or not shown and not doubt, at
                if not shown:       # ... and where nobody said since, of this very mark, that it is no door's tag
                    assert not [e for e in w.log if e[0] == m and e[4] == "Ann" and not any(f[0] == m and f[3] == "yes" for f in w.log[w.log.index(e):])
                                and not any(k2[0] == g["id"] for k2 in e[2] for g in w.pages.values())], at
            if shown and shown[-1][3] == "not_sure":
                assert state[k] != "counted", at
        for m, outline in {(e[0], e[1]) for e in w.log}:
            # (a No of a floor's picture is about the sheets in use: which outline it was said of is not known once its sheet is gone)
            live = [e for e in w.log if (e[0], e[1]) == (m, outline) and (e[4] != "Ann" or any(k[0] == g["id"] for k in e[2] for g in w.pages.values()))]
            if not live:
                continue
            _m, _o, shown, verdict, who, here = live[-1]
            mine = {k: state[k] for k, v in there.items() if v[:2] == (m, outline)}
            if verdict == "yes":                    # THE NEWEST ANSWER IS IN EFFECT where it was given ...
                assert all(s == "counted" for k, s in mine.items() if k in shown), at
            elif verdict == "no":
                assert all(s == "out" for k, s in mine.items() if k in shown or not here), at
            if verdict != "not_sure" and (mine or verdict == "yes") and not any(k in shown for k in mine) and not (mine and set(mine.values()) == {{"yes": "counted", "no": "out"}[verdict]}):
                # ... or named with the reason why not: its places are not on the drawings
                assert re.search(rf"{who} on [^;]* said [^;]*\b{m}\b[^;]* {'is' if verdict == 'yes' else 'is not'} a door tag", said), at
        gone = [e for e in w.log if e[4] == "Ann" and not any(k[0] == g["id"] for k in e[2] for g in w.pages.values())]
        for i, (m, *_rest) in enumerate(w.log):
            if w.log[i] in gone and not any(e[0] == m and e[3] != "not_sure" for e in w.log[i + 1:]) and any(state[k] != "out" for k, v in there.items() if v[0] == m):
                assert re.search(rf"Ann on [^;]* said {m} on sheet [^;]* is not a door tag", said), at
        if card is not None:                        # NO OTHER MARK'S ANSWER IS TOUCHED
            its = {(u["mark"], w.log[-1 - i][1]) for i, u in enumerate(reversed(card["asked"]["units"]))}
            answered = {(e[0], e[1]) for e in w.log[:-len(its)] if e not in gone}
            for k, v in was.items():
                if v[:2] not in its and v[:2] in answered:
                    assert state[k] == before[k], at
        ids = [q["group_id"] for q in mq.every("p", w.items(), w.answers, prefix="wq-")]
        assert len(ids) == len(set(ids)), at
        # every place that waits is in one question, and none that is settled
        asked = [(p["sheet"], p["box"][0] + 9) for q in mq.every("p", w.items(), w.answers, prefix="wq-") if q["answer"] not in ("yes", "no") for p in q["places"]]
        waits = [(s, p["x"]) for s, g in w.pages.items() for p in g["spots"] if state[(g["id"], p["x"])] == "waits" and not (p["mark"] == "K1" and "K1" in w.fan)]
        assert len(asked) == len(set(asked)) and set(waits) <= set(asked) and all(state[(w.pages[s]["id"], x)] == "waits" for s, x in asked), at


@pytest.mark.parametrize("seed", range(6))
def test_the_same_through_the_app_itself(seed):
    """the questions, the answers and the takeoff's lines as the screens get them, on drawn pages"""
    r = random.Random(1000 + seed)
    w, plans, saw = L._world(), {}, {}
    known = ["A-101.00", "A-102.00", "A-104.00"]                              # (floors with counted doors of their own; A-103.00 has none)
    for _step in range(7):
        free = sorted({*known, "A-103.00"} - set(plans))
        if not plans or free and r.random() < 0.45:
            marks = [(r.choice(["C01", "C02"]), r.choice(["pill", "pill", "diamond"])) for _ in range(r.randint(1, 3))]
            plans[new := r.choice(free)] = (marks, r.random() < 0.7)
            saw = {k: v for k, v in saw.items() if k[0] != new}
        elif len(plans) > 1 and r.random() < 0.3:
            plans.pop(r.choice(sorted(plans)))
        _reads(w, {s: _two(*marks, doors=d) for s, (marks, d) in plans.items()})
        qs = M._qs(w)
        if qs and r.random() < 0.8:
            q, verdict = r.choice(qs), r.choice([YES, YES, NO])
            w.answer(q, verdict)
            for p in q["places"]:
                saw[(p["sheet"], p["box"][0])] = verdict
        health = w.run(lambda: L.C.server._glyph_evidence(T.PID, "", everything=True))
        counted, lost = {}, set()
        for h in health:
            for p in (h.get("proven") or {}).get("places") or () if h.get("kind") == mq.UNLISTED else ():
                key = (h["sheet"], p["box"][0])
                counted[h["subject"]] = counted.get(h["subject"], 0) + (h["sheet"] in known)
                lost |= {h["subject"]} - {m for m in ("C01", "C02") if h["sheet"] in known}
                assert saw.get(key, YES if plans[h["sheet"]][1] else None) == YES, (seed, key)
        for m in ("C01", "C02"):
            assert sum(_n(w, m)) == counted.get(m, 0), (seed, m)
            drawn = any(m == k for marks, _d in plans.values() for k, _o in marks)
            assert not drawn or M._lines(w, m), (seed, m)                       # never silence
            assert m not in lost or f"{m} on sheet A-103.00, the floor of which is not known" in _why(w, m), (seed, m)


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
