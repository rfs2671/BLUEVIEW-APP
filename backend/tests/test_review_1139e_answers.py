"""WHAT A PERSON SAID IS COUNTED ONCE, WHERE THEY SAID IT, AND CAN BE SEEN AND TAKEN BACK (review 2026-12-24): two ways to name a
tag on one sheet, a tap on a place the sheet already asks about, a sheet drawn for several floors, the same PDF in two drawing
sets, two things printed at one place, tags drawn one above the other. Through the real routes and the real takeoff, over
made-up records and drawings only (the repo is public)."""
import copy
import sys
from pathlib import Path

import pytest
from bson import ObjectId
from fastapi import HTTPException

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import drawn_plan_world as D  # noqa: E402
import server  # noqa: E402
import test_a_person_confirms_what_the_drawing_read_cannot_settle as T  # noqa: E402
import test_review_1139d_answers_hold as H  # noqa: E402
from lib import plan_sheet_check as sc  # noqa: E402
from lib import plan_spot_questions as Q  # noqa: E402

GAP = {(2, "D36"): (9, 10)}         # one printed D36 the app could not read, at PLACE
PLACE = (900.0, 320.0)


def places(w):
    return [q for q in w.open() if q["kind"] == "spot"]


def person_rows(w):
    return [r for r in w.run(lambda: server._glyph_evidence(T.PID, "", everything=True))
            if (r.get("payload") or {}).get("count_basis") == "person"]


def at_of(w):
    s = w.groups()[0]["spots"][0]
    return s["x"], s["y"]


def undo(w, row, user=T.MARIA):
    b = server.SpotAnswer(verdict="not_sure", shown=row["shown"], seen=row["seen"])
    return w.run(lambda: server.answer_spot_question(T.PID, row["group_id"], row["spot_id"], b, current_user=user))


# ── two ways to name a tag on one sheet ─────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("mark,d36,f1", [("D36", 11, 16), ("F1", 10, 17)])
def test_a_yes_and_another_tag_tapped_on_the_same_sheet_both_count(mark, d36, f1):
    w = H.World(GAP, extra=[H.item()]).prepare()
    w.say(places(w)[0], "yes")
    w.tap(1500, 1200)
    w.say(places(w)[0], "yes", mark=mark)
    w.settle(mark)
    assert w.count() == (d36, "exact")
    assert w.count("F1") == (f1, "exact")
    rows = person_rows(w)
    assert len({(r["page_id"], r["ordinal"]) for r in rows}) == len(rows) == 2


@pytest.mark.parametrize("first", ["not_sure", "no", None])
@pytest.mark.parametrize("off", [0, 7, 13])
def test_a_tap_on_a_place_the_sheet_already_knows_asks_that_place_and_counts_it_once(first, off):
    w = H.World(GAP, extra=[H.item()]).prepare()
    if first:
        w.say(places(w)[0], first)
        assert w.tap(at_of(w)[0] + off, at_of(w)[1]) == {"added": 0, "reopened": 1, "already": 0}
        assert not [c for c in w.db[sc.COLLECTION].docs for p in c["places"]], "a second place for one tag"
        q, = places(w)
        assert q["tag"] == "D36" and q["followup"], "the place that was tapped is the one asked, outside the limit"
    w.settle()
    assert w.count() == (10, "exact")


def test_a_tag_a_person_named_is_not_asked_again_when_a_later_reading_lists_it():
    w = H.World(extra=[H.item()]).prepare()
    x, y = T._live(2, "D36", 9, 10)["unseated"][0]
    w.tap(x + 3, y)
    w.settle()
    assert w.count() == (10, "exact")
    w.ref = dict(GAP)
    w.prepare()
    assert not [q for q in w.open() if q["kind"] != "complete"], "asked twice about one place"
    w.settle()
    assert w.count() == (10, "exact")


def test_a_tag_a_person_put_aside_and_a_yes_beside_it_are_both_kept():
    """the tap was beside a tag the sheet's own question holds: naming both counts both"""
    w = H.World(GAP, extra=[H.item()]).prepare()
    x, y = at_of(w)
    w.say(places(w)[0], "not_sure")
    w.tap(x + 26, y)
    w.settle()
    assert w.count() == (11, "exact")


# ── a sheet drawn for several floors ────────────────────────────────────────────────────────────────────────────────────
TYPICAL = {"kind": "typical_floor_sheet", "sheet": T.FLOORS[2][0], "subject": T.FLOORS[2][0], "track": "filed",
           "detail": f"{T.FLOORS[2][0]} (filed set): one drawing titled for floors 2, 3, 4: each tag is counted once on each"}


def test_a_tag_a_person_names_on_a_typical_floor_stands_on_every_one_of_its_floors():
    assert Q.typical_levels_of([TYPICAL], "filed", T.FLOORS[2][0]) == ["2", "3", "4"], "the test's own sentence is not the reading's"
    w = H.World(extra=[H.item(), TYPICAL]).prepare()
    w.tap(1500, 1200)
    q, = places(w)
    assert "floors 2, 3 and 4" in q["help"]
    w.settle()
    row, = person_rows(w)
    assert row["payload"]["typical_levels"] == ["2", "3", "4"]


@pytest.mark.parametrize("n", [1, 2])
def test_an_outline_named_on_a_typical_floor_is_counted_once_a_floor(n):
    w = H.World(extra=[H.item([dict(H.SPOT, x=800.0 + 200 * i) for i in range(n)]), TYPICAL]).prepare()
    w.settle()
    assert [r["payload"].get("typical_levels") for r in person_rows(w)] == [["2", "3", "4"]] * n


# ── the floor look waits for the places it depends on ───────────────────────────────────────────────────────────────────
def test_the_floor_look_is_never_a_question_whose_yes_is_refused():
    """three floors, each with one small table of marks: more than the limit"""
    w = H.World({(lv, "D36"): (9, 11) for lv in (2, 3, 4)})
    for lv in (2, 3, 4):
        live = T._live(lv, "D36", 9, 11)
        live["tables"] = [(x, y, [300.0 * lv, 200.0, 300.0 * lv + 400, 500.0]) for x, y in live["unseated"]]
        w.live[(lv, "D36")] = live
    w.prepare()
    asked = 0
    for _ in range(6):
        qs = w.open()
        if not qs:
            break
        w.say(qs[0], "no" if qs[0].get("table_rows") else "yes")
        asked += 1
    assert not w.open(), "a question that can never be answered"
    assert asked == 3
    assert [Q.state(g) for g in w.groups()].count("complete") == 2, "the floor look kept its place"


# ── a tap is remembered ─────────────────────────────────────────────────────────────────────────────────────────────────
def excused(x, y, mark="D36", why="wall tag"):
    return dict(x=x, y=y, family=T.FAMILY, mark=mark, why=why, kind="x")


def with_excused(*places_):
    return sc.health_item(T.FLOORS[2][0], "filed", T.FLOORS[2][1], [], [dict(x=100.0, y=100.0, mark="F1", noun="door")],
                          {t: T.FAMILY for t in T.TAGS}, (T.FAMILY,), {}, (), excused=places_)


def test_a_tap_on_a_place_the_app_left_out_is_still_asked_after_the_drawing_is_prepared_again():
    w = H.World(extra=[with_excused(excused(800.0, 700.0))]).prepare()
    assert w.tap(800, 700)["reopened"] == 1
    for _ in range(3):
        w.prepare()
        assert len(places(w)) == 1 and w.count() == (9, "at least")
    w.say(places(w)[0], "yes", mark="D36")
    w.settle()
    w.prepare()
    assert w.count() == (10, "exact")


# ── nothing left out is dropped ─────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("dx", [0.0, 3.0, 7.0])
def test_two_marks_left_out_at_one_place_are_both_listed_and_each_can_be_counted(dx):
    w = H.World(extra=[with_excused(excused(800.0, 700.0, "D36", "a wall tag"), excused(800.0 + dx, 700.0, "F1", "a drain"))]).prepare()
    rows = w.listed()["not_counted"]
    assert [(r["mark"], r["why"]) for r in rows] == [("D36", "a wall tag"), ("F1", "a drain")]
    assert len({r["spot_id"] for r in rows}) == 2
    b = server.SpotAnswer(verdict="tag", shown=rows[1]["shown"], seen=rows[1]["seen"])
    w.run(lambda: server.answer_spot_question(T.PID, rows[1]["group_id"], rows[1]["spot_id"], b, current_user=T.MARIA))
    for _ in range(2):
        assert w.count("F1")[0] == 17 and w.count()[0] == 9
        assert [r["counted"] for r in w.listed()["not_counted"]] == [False, True]
        w.prepare()


def test_a_place_left_out_beside_an_outline_that_is_asked_about_is_still_listed():
    it = sc.health_item(T.FLOORS[2][0], "filed", T.FLOORS[2][1], [dict(H.SPOT)], [], {t: T.FAMILY for t in T.TAGS}, (), {}, (),
                        excused=[excused(803.0, 700.0)])
    w = H.World(extra=[it]).prepare()
    assert [r["why"] for r in w.listed()["not_counted"]] == ["wall tag"] and len(places(w)) == 1


# ── what a person said can be seen, and taken back ──────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("said,counted", [("no", False), ("yes", True)])
def test_an_answer_about_a_printed_tag_can_be_seen_and_taken_back_when_the_floor_is_done(said, counted):
    w = H.World(GAP).prepare()
    w.say(places(w)[0], said)
    w.settle()
    assert w.count() == (10 if counted else 9, "exact")
    row, = w.listed()["not_counted"]
    assert (row["mark"], row["counted"], row["person"]) == ("D36", counted, True) and "Maria Lopez" in row["why"]
    listed = sc.left_out([], [], w.run(lambda: server._spot_groups_now(T.PID)))
    assert [r["why"] for r in listed] == [row["why"]], "the export does not list it"
    undo(w, row, H.JOE)
    assert w.count()[1] == "at least" and len(places(w)) == 1
    w.say(places(w)[0], "no" if counted else "yes")
    w.settle()
    assert w.count() == (9 if counted else 10, "exact")


def test_a_wrong_mark_given_to_an_outline_can_be_seen_and_taken_back():
    w = H.World(extra=[H.item([H.SPOT])]).prepare()
    w.say(places(w)[0], "yes", mark="F1")
    w.settle()
    assert w.count("F1") == (17, "exact")
    row, = w.listed()["not_counted"]
    assert row["mark"] == "F1" and row["counted"] and "Maria Lopez" in row["why"]
    undo(w, row)
    w.settle("D36")
    assert w.count("F1") == (16, "exact") and w.count() == (10, "exact")


# ── one PDF in two drawing sets ─────────────────────────────────────────────────────────────────────────────────────────
class TwoSets(H.World):
    """floor 2 of the filed set is also a sheet of the latest set: the same file, or another one"""
    LATER = str(ObjectId())

    def __init__(self, same, refusals=GAP, extra=()):
        super().__init__(refusals, extra)
        self.hash2 = T.FILE_HASH if same else "otherhash"
        for r in [copy.deepcopy(r) for r in self.db.plan_records.docs if str(r["page_id"]) == T.OIDS[2]]:
            r.pop("_id", None)
            r["payload"]["track"] = "post_co"
            self.db.plan_records.docs.append(dict(r, page_id=self.LATER, file_id="f-2", file_hash=self.hash2, drawing_track="post_co"))
        cen = [copy.deepcopy(c) for c in self.db.plan_records.docs if c.get("record_type") == "glyph_census"
               and (c.get("track") or "filed") == "filed"]
        for c in cen:
            c.pop("_id", None)
            self.db.plan_records.docs.append(dict(c, track="post_co"))
        self.extra += [dict(h, track="post_co") for h in self.extra]
        if (2, "D36") in self.ref:
            h = dict(T._health(2, "D36", *self.ref[(2, "D36")]), counted=9, track="post_co")
            self.extra.append(dict(h, detail=h["detail"].replace("(filed set)", "(post_co set)")))

    def pages(self):
        p = dict(T._page(2, hash_=self.hash2), page_id=self.LATER, file_id="f-2", drawing_track="post_co")
        return {**super().pages(), ("post_co", T.FLOORS[2][0]): p}

    def run(self, coro_fn):
        if not any(str(d["_id"]) == self.LATER for d in self.db.document_page_index.docs):
            d = next(copy.deepcopy(d) for d in self.db.document_page_index.docs if str(d["_id"]) == T.OIDS[2])
            self.db.document_page_index.docs.append(dict(d, _id=ObjectId(self.LATER), file_id="f-2", file_hash=self.hash2))
        w = self
        own = server._glyph_pages, server._glyph_page_ids

        async def inner():
            async def pages(_p, **_how):
                ps = w.pages()
                return [("filed", [p for (t, _s), p in ps.items() if t == "filed"]),
                        ("post_co", [p for (t, _s), p in ps.items() if t == "post_co"])], {}
            ids_ = server._glyph_page_ids

            async def ids(p):
                return list(dict.fromkeys(list(await ids_(p)) + [w.LATER]))
            before = server._glyph_pages, server._spot_current_items
            items_ = server._spot_current_items

            async def items(p):
                a, b, f = await items_(p)
                return a, b, {**f, "f-2": {"r2_key": "k2"}}
            server._glyph_pages, server._glyph_page_ids, server._spot_current_items = pages, ids, items
            try:
                return await coro_fn()
            finally:
                (server._glyph_pages, server._spot_current_items), server._glyph_page_ids = before, ids_
        try:
            return super().run(inner)
        finally:
            assert (server._glyph_pages, server._glyph_page_ids) == own


def in_sets(w):
    return sorted((r["payload"]["track"], str(r["page_id"]) == w.LATER, tuple(r["payload"]["label_at"])) for r in person_rows(w))


@pytest.mark.parametrize("same,asked", [(True, 1), (False, 2)])
def test_one_pdf_in_two_sets_is_asked_about_once_and_counted_in_both(same, asked):
    w = TwoSets(same).prepare()
    qs = [m for q in places(w) + [q for q in w.open() if q["kind"] == "spot_group"] for m in q.get("members") or [q]]
    assert len(qs) == asked
    w.settle()
    at = at_of(w)
    assert in_sets(w) == [("filed", False, at), ("post_co", True, at)]
    assert not w.open()


def test_an_outline_in_a_pdf_that_is_in_two_sets_is_asked_about_once():
    w = TwoSets(True, {}, [H.item([H.SPOT])]).prepare()
    assert len(places(w)) == 1
    w.settle()
    assert in_sets(w) == [("filed", False, (800.0, 700.0)), ("post_co", True, (800.0, 700.0))]


def test_an_answer_outlives_the_set_it_was_given_in():
    """the filed set gets a new drawing; the latest set still holds the one that was answered"""
    w = TwoSets(True).prepare()
    w.settle()
    w.hash[2] = "newfile"
    w.ref = {}
    w.prepare()
    assert not [q for q in w.open() if q["kind"] != "complete"], "the place was answered on this very drawing"
    assert [r[0] for r in in_sets(w)] == ["post_co"]


# ── tags drawn one above the other, and one tag printed twice ───────────────────────────────────────────────────────────
def letters(s, x, y):
    s.line("", [(x - 4, y - 3), (x - 4, y + 3), (x - 1, y + 1), (x - 1, y - 1), (x - 4, y - 3)], False)
    return s.line("", [(x + 1, y - 3), (x + 4, y - 2), (x + 2, y), (x + 4, y + 2), (x + 1, y + 3)], False)


def tap(w, q, pts):
    pg = D.open_page(w.path, 1)
    b = Q.floor_box(pg)
    pg.close()
    body = server.SpotMissing(group_id=q["group_id"], seen=q["seen"], taps=[
        {"x": (x - b[0]) / (b[2] - b[0]), "y": (y - b[1]) / (b[3] - b[1])} for x, y in pts])
    return w.run(lambda: server.tap_missing_tags(D.PID, body, current_user=D.USER))


@pytest.mark.parametrize("together", [True, False])
@pytest.mark.parametrize("gap", [13, 16])
def test_two_tags_drawn_one_above_the_other_are_two_taps(together, gap):
    s = D.Sheet()
    for i in range(2):
        s.real("D3", 120 + 130 * i, 150, "rect", door="", tag="")
    for y in (400, 400 + gap):
        letters(s.outline("rect", "", 600, y), 600, y)
    s.door("", 640, 420)
    w = D.World([s]).prepare()
    floor = lambda: next(q for q in w.open() if q["kind"] == "complete")
    if together:
        assert tap(w, floor(), [(601, 399), (599, 401 + gap)])["added"] == 2
    else:
        q = floor()
        assert tap(w, q, [(601, 399)])["added"] == 1
        assert tap(w, q, [(600, 402)])["already"] == 1, "the same tag again"
        assert tap(w, q, [(599, 401 + gap)])["added"] == 1
    w.settle(lambda q: ("yes", "D3" if q.get("marks") else None))
    assert w.count() == (4, "exact")
    w.prepare()
    assert w.count() == (4, "exact") and not w.open()


def test_two_taps_on_one_picture_are_two_places_even_with_no_outline_to_tell_them_apart():
    w = H.World(extra=[H.item()]).prepare()
    q = w.floor()
    body = server.SpotMissing(group_id=q["group_id"], seen=q["seen"], taps=[
        {"x": 800 / H.SHEET[0], "y": y / H.SHEET[1]} for y in (700, 712)])
    assert w.run(lambda: server.tap_missing_tags(T.PID, body, current_user=T.MARIA))["added"] == 2
    w.settle()
    assert w.count() == (11, "exact")


@pytest.mark.parametrize("layers", [(D.DOORL, D.TAGL), ("", "")])
@pytest.mark.parametrize("between", [0.2, 40.0])
def test_a_tag_printed_twice_is_one_tag_whatever_stands_between_the_two_prints(layers, between):
    s = D.Sheet()
    for i in range(4):
        s.real("D3", 120 + 130 * i, 150, door=layers[0], tag=layers[1])
    s.real("D3", 600, 400, door=layers[0], tag=layers[1])
    s.tag("D3", 600.4, 400, layer=layers[1])                                 # the second print
    s.real("D3", 600 + between, 600, door=layers[0], tag=layers[1])                 # another tag, between them from left to right
    w = D.World([s]).prepare()
    assert w.count()[0] == 6


# ── a floor answer is saved whole or not at all ─────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("fails_at", [1, 2, 3, 4])
def test_one_answer_for_floors_of_both_kinds_is_never_half_saved(fails_at, monkeypatch):
    third = sc.health_item(T.FLOORS[3][0], "filed", T.FLOORS[3][1], [], [dict(x=100.0, y=100.0, mark="F1", noun="door")],
                           {t: T.FAMILY for t in T.TAGS}, (T.FAMILY,), {}, ())
    w = H.World(GAP, extra=[third]).prepare()
    w.say(places(w)[0], "yes")
    q, = w.open()
    assert q["kind"] == "complete_group" and len({m["group_id"][:3] == "sc-" for m in q["members"]}) == 2
    kinds = (sc.COLLECTION, Q.COLLECTION)
    was = {c: copy.deepcopy(w.db[c].docs) for c in kinds}
    store, n = type(w.db[sc.COLLECTION]), [0]
    real = store.update_one

    async def breaks(self, *a, **k):
        n[0] += 1
        if n[0] == fails_at:
            raise RuntimeError("connection lost")
        return await real(self, *a, **k)
    monkeypatch.setattr(store, "update_one", breaks)
    try:
        w.say(q, "yes")
        saved = True
    except (RuntimeError, HTTPException):
        saved = False
    monkeypatch.setattr(store, "update_one", real)
    said = [[(d.get("completeness") or {}).get("answer") for d in w.db[c].docs] for c in kinds]
    if saved:
        assert said == [["yes"], ["yes"]]
    else:
        assert {c: w.db[c].docs for c in kinds} == was
