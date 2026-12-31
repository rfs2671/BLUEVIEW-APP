"""ONE FLOOR, TWO KEYS. An answer or a hole's number stored while the set's 2nd floor was called "level_2" is about the same floor once the set shows that LEVEL 2
is its 2nd floor; and it is about no other floor. What cannot be placed is asked again, and its number goes to no other hole. Made-up buildings."""
from __future__ import annotations

import asyncio
import json
import logging
import random
import re
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent.parent)]

import test_a_set_of_levels_is_told_in_levels as T  # noqa: E402
import test_sleeve_drawing_routes as R  # noqa: E402
import test_sleeve_shop_drawing_places as M  # noqa: E402
from lib import plan_clash as C, plan_clash_answers as A, plan_clash_run as RUN, plan_count_questions as Q, plan_floor_names as FN  # noqa: E402
from lib import plan_room_questions as RQ, plan_sheet_kind as K, plan_sleeve_numbers as NO, plan_sleeve_store as S, plan_title_floors as TF  # noqa: E402

NTH = {"1": "FIRST", "2": "SECOND", "3": "THIRD"}


@pytest.fixture(autouse=True)
def fresh():
    R.server._SLEEVE_FLOORS.clear()
    logging.disable(logging.CRITICAL)
    yield
    logging.disable(logging.NOTSET)


# ---- the clash list

def floors_were_numbers(result):
    """How the results were told before: LEVEL 2, counted as floor 2 to be compared, stayed floor 2 in them (plan_sheet_kind.as_printed as it was)."""
    mark, shown = TF.COUNTS_IN_LEVELS, repr(TF.COUNTS_IN_LEVELS)[1:-1]
    return K._words_changed(result, lambda k, v: v if k in ("sheet_title", "title") and v.count(mark) == 1 and v.endswith(mark) else v.replace(mark, "").replace(shown, ""))


def clash_lines(job, before=False, change=None):
    with patch.object(K, "as_printed", floors_were_numbers if before else K.as_printed):
        res = RUN.compare(job, T._no_page)["result"]
    if before:
        res.pop("floor_names", None)
    rows = [dict(r, _id=f"r{i}") for i, r in enumerate(C.pass_rows(res, project_id="p", company_id=None, now=T.T.datetime.now(T.T.timezone.utc)))]
    if change:
        change(rows)
    return A.mark(C.route_payload(rows))


def said_of(lines):
    return [dict(A.make(None, i, project_id="p", company_id="c", answer=A.REAL, note="", undo=False, over=0, user_id="u", name="Ann", role="admin", at="2026-12-28T10:00:00"), _id=str(n))
            for n, i in enumerate(lines)]


def standing(docs, lines):
    got, _gone = A.bind(docs, lines)
    by = {i["id"]: i for i in lines}
    return {k for k, d in got.items() if A.view(d, by[k], "u")["answer"]}


def test_every_answer_of_a_set_told_in_levels_still_stands():
    old, new = clash_lines(T._in_levels(T._job()), before=True), clash_lines(T._in_levels(T._job()))
    assert {f for i in old for f in i.get("floors") or ()} == {"1", "2", "3"} and {f for i in new for f in i.get("floors") or ()} == {"level_1", "level_2", "level_3"}
    assert len(old) == 6 and standing(said_of(old), new) == {i["id"] for i in new}


def test_an_answer_of_the_new_reading_stands_on_the_next_one():
    lines = clash_lines(T._in_levels(T._job()))
    assert standing(said_of(lines), clash_lines(T._in_levels(T._job()))) == {i["id"] for i in lines}


def test_a_line_that_changed_beside_the_floors_name_is_open_again():
    def deeper(rows):
        for r in rows:
            for k in ("into_in", "depth_in"):
                if isinstance(r.get(k), (int, float)):
                    r[k] = r[k] + 9
            for m in r.get("marks") or ():
                m[0] = m[0] + 30
            if isinstance(r.get("crop"), dict) and r["crop"].get("marks"):
                r["crop"]["marks"] = [[v + 30 for v in m] if isinstance(m, (list, tuple)) and all(isinstance(v, (int, float)) for v in m) else m for m in r["crop"]["marks"]]
    old = clash_lines(T._in_levels(T._job()), before=True)
    new = clash_lines(T._in_levels(T._job()), change=deeper)
    was = {i["id"]: i["shown"] for i in clash_lines(T._in_levels(T._job()))}
    other = {i["id"] for i in new if was.get(i["id"]) != i["shown"]}
    assert other and not standing(said_of(old), new) & other


def test_a_set_told_in_levels_is_compared_the_same_beside_another_set_told_in_floors():
    """Two drawing sets of one job: the levels of the one are neither the floors of the other nor missing from it."""
    job = T._in_levels(T._job())
    other = {"page_id": "zz", "file_id": "zz", "page_number": 1, "sheet_number": "A-102.00", "sheet_title": "2ND FLOOR PLAN", "track": "other"}
    both = dict(job, pages=[*job["pages"], other], by_track=[*job["by_track"], ("other", [other])])
    alone, beside = clash_lines(job), clash_lines(both)
    mine = [i for i in beside if (i.get("track") or "filed") != "other"]
    assert [i.get("floors") for i in mine] == [i.get("floors") for i in alone] and len(alone) == 6
    assert not [f for i in mine for f in i.get("floors") or () if str(f).isdigit()]


def line(on, printed, **marks):
    return {"spelled": {"printed": printed, **marks}, "shown": "now", "floors": on}


def test_a_set_that_prints_both_names_keeps_them_apart():
    """LEVEL 2 and 2ND FLOOR of one set may be two storeys: a mark stored of floor 2 is no mark of level 2 there."""
    names = FN.of_tracks([("filed", [{"sheet_title": t} for t in ("LEVEL 2 PLAN", "MEZZANINE PLAN", "2ND FLOOR PLAN", "3RD FLOOR PLAN")])])
    assert not names["levels"]
    assert not FN.same_but_for_the_name({"floors": ["2"]}, "m", line(["level_2"], ["level_2"], floors=["m"]))
    assert not FN.floors_meet({"floors": ["2"]}, {"level_2"}, line(["level_2"], ["level_2"]))
    assert FN.now_of("level_2", None, names["tracks"] and {"printed": names["tracks"]["filed"]}) == "level_2"
    assert FN.now_of("2", None, {"printed": names["tracks"]["filed"]}) == "2"


def test_what_the_sheets_printed_decides_when_it_is_known():
    now = line(["2"], ["level_2"], levels=["m"])
    assert FN.same_but_for_the_name({"floors": ["level_2"], "printed": ["level_2"]}, "m", now)
    assert not FN.same_but_for_the_name({"floors": ["level_2"], "printed": ["3"]}, "m", now)
    assert not FN.same_but_for_the_name({"floors": ["level_2"]}, "another mark", now)


# ---- the sleeve drawing

def spelled(doc, style):
    """A reading whose floors the set calls LEVEL n; "ground": its 1st floor GROUND."""
    t = json.dumps(S.unpack(doc["data"]))
    if style == "level":
        t = re.sub(r"\b(FIRST|SECOND|THIRD) FLOOR", lambda m: f"LEVEL {list(NTH.values()).index(m.group(1)) + 1}", t).replace("FLOOR_", "LEVEL_")
    if style == "ground":
        t = t.replace("FIRST FLOOR", "GROUND FLOOR")
    return dict(doc, data=S.pack(json.loads(t)))


def proven(doc, printed):
    """The reading after the set numbered its floors: the numbered titles, and what the sheets print."""
    held = dict(S.unpack(doc["data"]), floor_names={"printed": printed})
    return dict(doc, data=S.pack(held), floor_names={"printed": printed})


LEVELS = {f: [f"level_{f}"] for f in "123"}
GROUND = {"1": ["ground"], "2": ["2"], "3": ["3"]}


def reread(db, doc):
    row = {k: v for k, v in doc.items() if k not in ("_id", "run", "created_at", "project_id")}
    with patch.object(R.server, "db", db):
        asyncio.run(R.server._write_sleeve_drawing(str(R.PROJ), [row], None))
    R.server._SLEEVE_FLOORS.clear()


def numbers(j):
    return {(s["service"], s["riser"], s["x"], s["y"]): s["no"] for s in j["sleeves"]}


def answered(db, key):
    """Two open pipe ends picked one after the other, so that the holes' numbers do not go by their places."""
    q = next(q for q in R.ask(db, "admin", ("GET", f"/{key}", None))[0].json()["questions"] if q["id"].startswith("ends:"))
    a, b = (c["id"] for c in q["choices"][:2])
    got = R.ask(db, "admin", *[c for v in ([b], [a, b]) for c in (("PUT", f"/{key}/answer", {"id": q["id"], "value": v}), ("GET", f"/{key}", None))])
    assert [r.status_code for r in got] == [200] * 4
    return numbers(got[-1].json())


def test_answers_and_numbers_follow_level_2_to_the_2nd_floor():
    db = R.db_with(spelled(R.held(), "level"))
    before = answered(db, "level_2")
    assert len(before) == 4
    reread(db, proven(R.held(), LEVELS))
    j = R.ask(db, "admin", ("GET", "/2", None), ("GET", "/level_2", None))
    assert numbers(j[0].json()) == before and not [q for q in j[0].json()["questions"] if q["id"].startswith("ends:")]
    assert j[1].status_code == 200 and numbers(j[1].json()) == before                   # a link of before still opens the floor


def test_an_answer_can_be_changed_and_taken_back_under_the_new_name():
    db = R.db_with(spelled(R.held(), "level"))
    before = answered(db, "level_2")
    reread(db, proven(R.held(), LEVELS))
    got = R.ask(db, "admin", ("PUT", "/2/answer", {"id": "ends:2", "value": None}), ("GET", "/2", None), ("PUT", "/2/answer", {"id": "ends:2", "value": "all"}), ("GET", "/2", None))
    assert [r.status_code for r in got] == [200] * 4
    assert any(q["id"] == "ends:2" for q in got[1].json()["questions"]) and numbers(got[3].json()) == before
    assert [a["id"] for a in db[S.ANSWERS].docs[0]["answers"] if a["id"].startswith("ends:")] == ["ends:2"]


def test_the_ground_floors_answers_follow_it_to_the_1st():
    rows = [r for r in R.ROWS if r.get("record_type") != "pipe_symbols"] + [M.ends("1", (120, 130, "sanitary", {}), (180, 130, "vent", {})),
                                                                           M.ends("2", (120, 130, "sanitary", {}), (180, 130, "vent", {}))]
    with patch.object(R, "ROWS", rows):
        doc = R.held()
    db = R.db_with(spelled(doc, "ground"))
    keys = [f["key"] for f in R.ask(db, "admin", ("GET", "", None))[0].json()["floors"]]
    assert "ground" in keys
    first = R.ask(db, "admin", ("GET", "/ground", None))[0].json()
    put = [("PUT", "/ground/answer", {"id": q["id"], "value": "all" if q["id"].startswith("ends:") else "yes"}) for q in first["questions"]]
    *codes, last = R.ask(db, "admin", *put, ("GET", "/ground", None))
    done, before = [c[2]["id"] for c, r in zip(put, codes) if r.status_code == 200], {**numbers(first), **numbers(last.json())}
    reread(db, proven(doc, GROUND))
    j = R.ask(db, "admin", ("GET", "/1", None))[0].json()
    of = lambda n: {k[:2]: v for k, v in n.items()}         # noqa: E731 - (the ground floor had no framing plan laid under it, so no distances to the grid)
    assert of(numbers(j)) == of(before) and len(before) == 2
    assert not {q["id"] for q in j["questions"]} & {re.sub("ground", "1", i) for i in done} and done


def test_a_floor_nobody_can_place_gives_its_numbers_to_no_other_hole():
    db = R.db_with(spelled(R.held(), "level"))
    before = answered(db, "level_2")
    reread(db, R.held())                                    # the next reading says SECOND FLOOR, and not that it was LEVEL 2
    one = R.ask(db, "admin", ("GET", "/2", None))[0].json()
    assert not set(numbers(one).values()) & set(before.values())
    assert any(q["id"].startswith("ends:") for q in one["questions"])                     # asked again, not lost
    again = answered(db, "2")
    assert again.keys() == before.keys() and not set(again.values()) & set(before.values())


def test_two_floors_shown_to_be_one_keep_no_number_that_named_two_holes():
    given = [{"floor": "level_2", "id": "a", "no": 1, "at": [0.0, 0.0]}, {"floor": "level_2", "id": "b", "no": 2, "at": [50.0, 0.0]},
             {"floor": "2", "id": "c", "no": 1, "at": [90.0, 0.0]}, {"floor": "2", "id": "b2", "no": 2, "at": [50.0, 0.0]}]
    ans = {NO.KEY: NO.by_floor(given, {"printed": {"2": ["2", "level_2"]}})}
    NO.settle(ans, ["2"])
    rows = [{"id": i, "at_pt": at} for i, at in (("a", [0.0, 0.0]), ("c", [90.0, 0.0]), ("b2", [50.0, 0.0]))]
    got = {r["id"]: r["no"] for r in NO.keep(rows, ans, "2", 1.0)}
    assert got["b2"] == 2 and 1 not in got.values() and len(set(got.values())) == 3


@pytest.mark.parametrize("floor,could,not_", [("level_2", ["1", "2", "3", "ground", "cellar"], ["level_1", "level_3"]), ("2", ["2", "level_2", "level_3"], ["1", "3", "ground", "cellar", "roof"]),
                                              ("ground", ["1", "level_1", "lobby"], ["2", "3"])])
def test_what_one_key_may_be(floor, could, not_):
    assert all(FN.may_be(floor, f) and FN.may_be(f, floor) for f in could) and not any(FN.may_be(floor, f) or FN.may_be(f, floor) for f in not_)


def test_the_first_floor_of_an_earlier_set_is_not_the_ground_floor_of_this_one():
    """1ST FLOOR over a GROUND floor, in the drawings before; in these GROUND is the 1st: the stored "1" is a storey up."""
    assert FN.now_of("1", None, {"printed": {"1": ["ground"], "2": ["2"]}}) is None
    assert FN.now_of("ground", None, {"printed": {"1": ["ground"], "2": ["2"]}}) == "1"


def made_up(rng):
    """(rows of a building's plumbing, its floors named FIRST, SECOND, THIRD)"""
    rows = []
    for i in range(rng.randint(1, 4)):
        x, y, sv = rng.uniform(40, 380), rng.uniform(40, 240), rng.choice(["sanitary", "vent"])
        rows += [M.riser(f, f"T-{i}", sv, x, y, f'{rng.choice([2, 3, 4])}" {w}') for f, w in zip("123", ("UP", "UP&DN", "DN"))]
    for f in "23":
        n = rng.randint(1, 4)
        rows.append(M.ends(f, *[(60 + 80 * j + rng.uniform(0, 20), 20 + rng.uniform(0, 200), rng.choice(["sanitary", "vent"]), {}) for j in range(n)]))
    return rows


@pytest.mark.parametrize("seed", range(30))
def test_made_up_buildings_stored_under_the_old_keys_and_read_again_under_the_new(seed):
    """Every answer is kept for the very places it was given on or its question is open again, and no hole ever gets a number another hole had."""
    rng = random.Random(seed)
    with patch.object(R, "ROWS", made_up(rng)):
        plain = R.held()
    style = rng.choice(["level", "ground"])
    was, person, given = spelled(plain, style), {"answers": []}, []
    names = {"level": LEVELS, "ground": GROUND}[style]
    old_key = {k: v[0] for k, v in names.items()}
    held = S.unpack(was["data"])
    base = dict(project_id="p", track="filed", made_at="x")
    where, picked = {}, {}                                    # {(floor, number): its hole}, {floor: the places a person picked}

    def draw(h, names_=None):
        docs = S.floors(h, S.of_set(FN.person_now(person, "filed", names_), "filed"), None, given, **base)
        given.extend(NO.given_by(docs, given, *([names_] if names_ else [])))
        return docs

    def look(docs, today):
        for d in docs:
            f = today.get(d["floor"]["key"], d["floor"]["key"])
            for s in d["sleeves"]:
                at = tuple(round(v) for v in s["at_pt"])
                assert where.setdefault((f, s["no"]), at) == at, f"{f}: number {s['no']} went to another hole"
    today = {v: k for k, v in old_key.items()}
    for _step in range(rng.randint(1, 3)):
        docs = draw(held)
        look(docs, today)
        for d in docs:
            q = next((q for q in d["questions"] if q["id"].startswith("ends:")), None)
            if q and rng.random() < 0.8:
                pick = [c["id"] for c in q["choices"] if rng.random() < 0.6]
                person = S.with_answer_of_set(person, "filed", q, q["id"], pick, "Ann", f"t{_step}", d["floor"]["key"])
                picked[today.get(d["floor"]["key"], d["floor"]["key"])] = len(pick)
    look(draw(held), today)
    before = {k: v for k, v in where.items()}
    shows = rng.random() < 0.6                              # does the next reading show which floor it is
    new = S.unpack((proven(plain, names) if shows else plain)["data"])
    docs = draw(new, {"printed": names} if shows else None)
    look(docs, {})
    for d in docs:
        f = d["floor"]["key"]
        still_open = any(q["id"].startswith("ends:") for q in d["questions"])
        if f in picked:
            assert shows or f == old_key[f] or still_open, "an answer is gone and nobody asks again"
            if shows:
                assert not still_open and {s["no"] for s in d["sleeves"]} >= {n for (g, n) in before if g == f and any(tuple(round(v) for v in s["at_pt"]) == before[g, n] for s in d["sleeves"])}
        if not shows and f != old_key[f]:
            assert not {s["no"] for s in d["sleeves"]} & {n for (g, n) in before if g == f}
    look(draw(new, {"printed": names} if shows else None), {})


# ---- the lists of what the engineer must decide, the counts and the rooms

def test_an_answer_on_a_sleeve_floors_list_follows_the_floor():
    from lib import plan_place_answers as PA
    doc = lambda key, floor: {"floor": {"key": key}, "trouble": [{"kind": "in_beam", "at_pt": [10.0, 20.0], "text": f"The hole on {floor} is in a beam 4 in wide"}],   # noqa: E731
                              "sleeves": [], "to_confirm": [], "questions": [], "not_drawn": []}
    was = PA.decide_lines(doc("level_2", "level 2"), "filed")
    assert was
    now = doc("2", "the 2nd floor")
    names = {"printed": {"2": ["level_2"], "3": ["level_3"]}}
    d = {"list": PA.floor_list("filed", "level_2"), "place": {"id": was[0]["id"]}, "shown": was[0]["shown"], "answer": "ok"}
    got = PA.of_today([d], now, "filed", names)
    here = PA.decide_lines(now, "filed")[0]
    assert [(x["place"]["id"], x["shown"]) for x in got] == [(here["id"], here["shown"])]
    assert PA.of_today([d], now, "filed", {"printed": {"2": ["2"], "3": ["3"]}}) == []           # the set does not show it


def test_what_was_said_of_a_floors_list_is_shown_and_can_be_changed_under_the_new_name(monkeypatch):
    """Over HTTP: said while the floor was "level_2", read back, taken as this person's own and answered over on "2"."""
    from lib.plan_sleeve_places import the_floor
    real = S.floors
    monkeypatch.setattr(S, "floors", lambda *a, **k: [dict(d, trouble=[{"no": 1, "text": f"Sleeve 1 is in a steel beam of {the_floor(d['floor']['key'])}", "of": [1], "kind": "beam", "certain": True}])
                                                      for d in real(*a, **k)])
    monkeypatch.setattr(R, "BASE", f"/api/projects/{R.PROJ}/sleeve-drawings")
    press = lambda t, a: {"items": [{"id": t["id"], "shown": t["shown"], "rev": (t.get("said") or {}).get("rev", 0)}], "answer": a}      # noqa: E731
    db = R.db_with(spelled(R.held(), "level"))
    t = R.ask(db, "admin", ("GET", "/level_2", None))[0].json()["decide"][0]
    assert R.ask(db, "admin", ("POST", "/level_2/decide-answers", press(t, "not_a_problem")))[0].status_code == 200
    reread(db, proven(R.held(), LEVELS))
    now = R.ask(db, "admin", ("GET", "/2", None))[0].json()["decide"][0]
    assert now["id"] != t["id"] and now["said"]["answer"] == "not_a_problem"
    assert R.ask(db, "admin", ("POST", "/2/decide-answers", press(now, "real_problem")))[0].status_code == 200
    last = R.ask(db, "admin", ("GET", "/2", None))[0].json()["decide"][0]
    assert last["said"]["answer"] == "real_problem" and len(db.plan_place_answers.docs) == 1


def count_item(title, printed):
    return {"source": Q.EQUIPMENT, "track": "filed", "set_label": "Filed", "trade": "M", "item": "FAN", "mark": "EF-1", "noun": "EF-1", "found": 1, "says": 2, "base": "", "against": "",
            "pages": [{"file_id": "f", "file_hash": "h", "file_name": "m.pdf", "page_number": 3, "page_id": "p", "sheet_number": "M-102", "sheet_title": title, "title_printed": printed,
                       "boxes": [[10, 10, 20, 20]], "levels": ["2nd floor"] if "2ND" in title else [title]}], "scope": "building", "proven": None}


def test_a_count_a_person_gave_holds_when_its_floor_gets_a_number():
    ask = lambda t, p: Q.questions([count_item(t, p)], "p")["units"][0]                          # noqa: E731
    old, new, other = ask("LEVEL 2 MECHANICAL PLAN", None), ask("2ND FLOOR MECHANICAL PLAN", "LEVEL 2 MECHANICAL PLAN"), ask("2ND FLOOR MECHANICAL PLAN", "2ND FLOOR MECHANICAL PLAN")
    assert old["id"] == new["id"] and old["pages"][0]["base_hash"] != new["pages"][0]["base_hash"]
    a = {old["id"]: Q.make_answer("p", "c", old, {}, Q.YES, user_id="u", name="Ann", role="admin", now="x")}
    assert Q.state(new, a) == (Q.YES, False)
    assert Q.of_this_picture(a[old["id"]], new) and not Q.of_this_picture(a[old["id"]], other)
    assert Q.state(other, a) == (None, True)                                                    # another title's floor: asked again


def test_a_rooms_answer_holds_when_its_floor_gets_a_number():
    def u(floors, box=(1.0, 2.0, 3.0, 4.0)):
        return RQ._seal({"kind": RQ.AREA_Q, "track": "filed", "name": "BEDROOM", "printed": 120.0, "table": 130.0, "offer": [], "places": [
            {"sheet": "A-102", "file_id": "f", "file_hash": "h", "page_number": 2, "box": list(box), "floors": floors, "times": 1}]})
    old, new = u([]), u(["2"])
    a = {old["id"]: RQ.make_answer("p", "c", old, RQ.YES, user_id="u", name="Ann", role="admin", now="2026-12-28", choice="plan")}
    st = RQ.state(new, a)
    assert st["answer"] == RQ.YES and not st["stale"]
    assert RQ.state(u(["2"], (1.0, 2.0, 3.0, 9.0)), a)["stale"]
