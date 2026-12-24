"""Floors that were answered one by one before are asked together again (ruled 2026-12-22: one picture tap per distinct
thickness, never the same look twice). Floors share a question when the source picture, the choices, the proposal and what
their earlier answers SAID are the same; which stored row said it, and when, never keeps them apart. Each floor keeps its own
earlier answer, its own history and its own revision."""
from __future__ import annotations

import copy
import random
from datetime import datetime, timedelta, timezone

import pytest

from lib import plan_deck_height as dh
from tests.test_deck_review_1133g import Job, arch, iv, rec

T0 = datetime(2026, 12, 21, 15, tzinfo=timezone.utc)
ORD = {2: "2ND", 3: "3RD", **{n: f"{n}TH" for n in range(4, 11)}}
DOC = dh.floors_doc_id("p")


def plan(a, b=None):
    return f"{ORD[a]}{'-' + ORD[b] if b else ''} FLOOR FRAMING PLAN"


def unread(sheet, a, b=None):
    return rec(sheet, plan(a, b), "SLAB THICKNESS AT FLOOR, U.O.N.:", sheet, bbox=[100, 100, 300, 112])


def read(sheet, inches, a, b=None):
    return rec(sheet, plan(a, b), f'SLAB THICKNESS AT FLOOR, U.O.N.: {inches}"', sheet)


def job(recs, ivs, j=None):
    st = {r["page_id"]: r for r in recs if r["discipline"] == "ST"}
    return (j or Job()).build(recs, ivs, [{"sheet_number": r["sheet_number"], "sheet_title": r["sheet_title"], "_id": p,
                                           "discipline": "ST"} for p, r in st.items()])


def one_by_one(j, said, names=("Ann",)):
    """the rows of an earlier version: one per floor, a HEIGHT and no evidence, each with its own id and time"""
    for n, (q, slab) in enumerate(zip(j.qs, said)):
        if slab is None:
            continue
        f2f = q["floor_to_floor_in"]
        j.a[f"old-{n}"] = {"_id": f"old-{n}", "project_id": "p", "answer": dh.PICK, "picked_inches": f2f - slab, "picked_text": "x",
                           "floor_to_floor_in": f2f, "level_token": q["level_token"], "level": q["level"], "floor": q["floor"],
                           "answered_by": names[n % len(names)], "answered_by_name": names[n % len(names)], "answered_by_role": "Admin",
                           "answered_at": T0 + timedelta(seconds=7 * n), "updated_at": T0 + timedelta(seconds=7 * n)}
    return j


def groups(j):
    return [[k.split("#")[0].split()[-1] for k in (a.get("floor_keys") or [dh.floor_key(a)])] for a in j.plan()["asks"]]


class Screen:
    def __init__(self, j, q):
        self.q, self.shown = q, dh.person_question(q, j.a)

    def tap(self, j, choice, who="Bo", n=60):
        doc, changed = dh.write_answer("p", "c", j.a.get(DOC), j.qs, j.a, choice, question_id=self.q["id"],
                                       evidence=self.shown["evidence"], floor_revs=self.shown["floor_revs"], user_id=who, name=who,
                                       role="admin", now=T0 + timedelta(minutes=n))
        j.a[DOC] = doc
        if changed:
            self.shown["floor_revs"] = {e["key"]: e["rev"] for e in doc["floors"] if e["key"] in self.shown["floor_revs"]}
        return changed


def refused(j, screen, choice, **kw):
    before = copy.deepcopy(j.a)
    with pytest.raises(dh.Refused) as e:
        screen.tap(j, choice, **kw)
    assert j.a == before                                   # nothing stored, not even for the floors nobody else touched
    return e.value


def rows(j):
    return {e["key"].split("#")[0].split()[-1]: e for e in j.a[DOC]["floors"]}


TYPICAL = [unread("S-204", 5, 7), arch("8.5")]
I3 = [iv(4, 5), iv(5, 6), iv(6, 7)]


# ── grouping ───────────────────────────────────────────────────────────────

def test_floors_answered_one_by_one_are_one_question_per_look():
    """Nine floors, each with its own earlier answer: an unread plan of one floor, two floors read the same, a typical plan that
    was not read, a floor whose structural figure differs from the answer, two floors on one sheet at another floor to floor."""
    recs = [unread("S-31", 2), read("S-32", 7, 3), read("S-33", 7, 4), unread("S-34", 5, 7), read("S-35", 11, 8),
            read("S-36", 7, 9, 10), arch("9")]
    j = one_by_one(job(recs, [iv(n, n + 1, 130) for n in range(1, 8)] + [iv(8, 9, 110), iv(9, 10, 110)]), [7] * 6 + [9, 7, 7])
    assert sorted(groups(j)) == [["1"], ["2", "3"], ["4", "5", "6"], ["7"], ["8", "9"]]
    assert all(s["answer"] is None for s in j.screen()) and all(a is None for a in j.applied())     # still nothing settles silently


@pytest.mark.parametrize("said,want", [([8, 8, 9], [["4", "5"], ["6"]]), ([8, 9, 10], [["4"], ["5"], ["6"]]),
                                       ([8, None, 8], [["4", "6"], ["5"]])])
def test_different_earlier_answers_stay_apart(said, want):
    assert groups(one_by_one(job(TYPICAL, I3), said)) == want


def test_not_sure_is_part_of_what_was_said():
    j = one_by_one(job(TYPICAL, I3), [8, 8, 8])
    j.a["old-1"].update(answer=dh.NOT_SURE, picked_inches=None)
    assert groups(j) == [["4", "6"], ["5"]]
    j.a["old-0"].update(answer=dh.NOT_SURE, picked_inches=None), j.a["old-2"].update(answer=dh.NOT_SURE, picked_inches=None)
    assert groups(j) == [["4", "5", "6"]]


def test_two_noes_to_the_same_figure_are_one_question_and_to_none_another():
    recs = [read("S-203", 8, 3), read("S-204", 8, 4), read("S-205", 8, 5), arch("8.5")]
    j = job(recs, [iv(2, 3), iv(3, 4), iv(4, 5)])
    for n, q in enumerate(j.qs[:2]):                       # an earlier version's No, floor by floor
        a = dh.make_answer("p", "c", dh.confirm_question("p", [q]), dh.NOT_SURE, user_id="u", name="Ann", role="admin", now=T0 + timedelta(minutes=n))
        j.a[a["_id"]] = a
    assert sorted(groups(j)) == [["2", "3"], ["4"]]
    s = next(x for x in j.screen() if len(x["floor_keys"]) == 2)
    assert s["rejected"] == '8"' and 'You said 8" was not right.' in s["where"]


# ── the sentence ───────────────────────────────────────────────────────────

def test_the_sentence_is_true_of_every_floor_in_the_question():
    j = one_by_one(job(TYPICAL, I3), [8, 8, 8])
    s, = j.screen()
    assert s["question"].startswith("Floors 4 to 6: ") and s["changed"] == 'Ann said 8". Please check it again.'
    j = one_by_one(job(TYPICAL, I3), [8, 8, 8], names=("Ann", "Bo", "Ann"))
    s, = j.screen()
    assert s["changed"] == ('For floors 4 and 6: Ann said 8". Please check it again. For the 5th floor: Bo said 8". Please check it again.')


def test_what_changed_is_said_for_the_floors_it_changed_for():
    """each floor was answered on its own plan; one plan now covers both, and only one floor's own sheet had a figure"""
    j = job([unread("S-203", 3), read("S-204", 12, 4)], [iv(2, 3), iv(3, 4)])
    for a in list(j.plan()["asks"]):
        j.answer(a, "slab:9")
    job([unread("S-210", 3, 4)], [iv(2, 3), iv(3, 4)], j)
    assert groups(j) == [["2", "3"]]
    said = j.screen()[0]["changed"]
    assert "For the 3rd floor: " in said and 'S-204 no longer prints 12"' in said.split("For the 3rd floor: ")[1], said
    assert "S-204" not in said.split("For the 3rd floor: ")[0], said


def test_who_entered_and_who_chose_is_said_per_floor():
    j = one_by_one(job(TYPICAL, I3), [8, 8, 8], names=("Ann", "Bo", "Bo"))
    j.a["old-0"]["entered"] = True
    s, = j.screen()
    assert s["other"]["note"] == 'For the 4th floor: Ann entered 8". For floors 5 and 6: Bo chose 8".', s["other"]
    keep = next(o for o in s["options"] if o["keep"])
    assert keep["detail"].startswith(s["other"]["note"])
    Screen(j, j.plan()["asks"][0]).tap(j, keep["id"], who="Cy")
    assert {k: (e.get("entered"), e.get("entered_by")) for k, e in rows(j).items()} == {
        "4": (True, "Ann"), "5": (None, None), "6": (None, None)}


# ── one answer, every floor's own row ──────────────────────────────────────

def test_one_answer_replaces_each_floors_own_earlier_answer():
    j = one_by_one(job(TYPICAL, I3), [8, 8, 8], names=("Ann", "Bo", "Cy"))
    old = copy.deepcopy(j.a)
    assert Screen(j, j.plan()["asks"][0]).tap(j, "slab:10", who="Dee")
    assert [a["height_in"] for a in j.applied()] == [114.0] * 3 and not j.plan()["asks"]
    assert {k: v for k, v in j.a.items() if k != DOC} == old                    # the earlier rows are never written
    for n, (k, who) in enumerate(zip("456", ("Ann", "Bo", "Cy"))):
        e = rows(j)[k]
        assert (e["rev"], e["from_rev"], e["answered_by_name"], e["picked_slab_in"]) == (1, 0, "Dee", 10.0)
        assert [(x["answered_by_name"], x["answered_at"]) for x in e["replaced"]] == [(who, T0 + timedelta(seconds=7 * n))]


def test_a_retry_changes_nothing():
    j = one_by_one(job(TYPICAL, I3), [8, 8, 8])
    s = Screen(j, j.plan()["asks"][0])
    again = copy.deepcopy(s)
    assert s.tap(j, "slab:10") is True and again.tap(j, "slab:10") is False


def test_back_changes_the_answer_and_can_go_back_to_the_earlier_one():
    j = one_by_one(job(TYPICAL, I3), [8, 8, 8], names=("Ann", "Bo", "Cy"))
    s = Screen(j, j.plan()["asks"][0])
    s.tap(j, "slab:10")
    s.tap(j, "slab:12", n=61)
    assert [a["height_in"] for a in j.applied()] == [112.0] * 3 and {e["rev"] for e in rows(j).values()} == {2}
    s.tap(j, "slab:8", n=62)
    assert [a["height_in"] for a in j.applied()] == [116.0] * 3
    assert [[x["answered_by_name"] for x in e["replaced"]] for e in rows(j).values()] == [["Ann", "Bo", "Bo"], ["Bo"] * 3, ["Cy", "Bo", "Bo"]]


def test_one_floor_of_an_answered_group_changes_alone():
    j = one_by_one(job(TYPICAL, I3), [8, 8, 8])
    Screen(j, j.plan()["asks"][0]).tap(j, "slab:10")
    one = next(q for q, _r in j.plan()["answered"] if q["level_token"] == "FLOOR_5")
    Screen(j, one).tap(j, "slab:12", n=61)
    assert [a["height_in"] for a in j.applied()] == [114.0, 112.0, 114.0]


# ── stale screens ──────────────────────────────────────────────────────────

def test_a_floor_answered_in_between_refuses_the_whole_group():
    j = one_by_one(job(TYPICAL, I3), [8, 8, 8])
    mine, theirs = Screen(j, j.plan()["asks"][0]), Screen(j, j.plan()["asks"][0])
    theirs.tap(j, "slab:10", who="Ann")
    one = Screen(j, next(q for q, _r in j.plan()["answered"] if q["level_token"] == "FLOOR_5"))
    mine.shown["floor_revs"] = {e["key"]: e["rev"] for e in j.a[DOC]["floors"]}       # mine is of after the group's answer
    one.tap(j, "slab:12", who="Cy", n=61)
    e = refused(j, mine, "slab:9")
    assert e.code == "answered_by_other" and 'Cy chose 12" slab for 5th floor' in e.message
    assert refused(j, theirs, "split").code == "answered_by_other"


def test_a_one_floor_screen_of_before_is_refused_once_the_floors_are_asked_together():
    j = one_by_one(job(TYPICAL, I3), [8, 8, 8])
    old = Screen(j, dh.group_question("p", [j.qs[1]]))
    assert refused(j, old, "slab:10").code == "refresh"


def test_a_question_on_screen_still_takes_its_answer_when_a_later_answer_makes_another_floor_look_like_it():
    """4 was Not sure before; 5 and 6 never answered. Marking 5 and 6 Not sure makes the three alike, and the question about 4
    is still on the same person's screen: nobody touched 4, so its answer is taken."""
    j = one_by_one(job(TYPICAL, I3), [8, None, None])
    j.a = {j.qs[0]["id"]: dict(j.a["old-0"], _id=j.qs[0]["id"], answer=dh.NOT_SURE, picked_inches=None)}
    four, rest = (Screen(j, a) for a in j.plan()["asks"])
    rest.tap(j, dh.UNSURE)                                                       # "Not sure", not the No beside it
    assert groups(j) == [["4", "5", "6"]] and j.screen()[0]["answer"] == "not_sure"
    four.tap(j, "slab:10", n=61)
    assert [a and a["height_in"] for a in j.applied()] == [114.0, None, None]


# ── split ──────────────────────────────────────────────────────────────────

def test_split_asks_each_floor_apart_and_is_remembered():
    j = one_by_one(job(TYPICAL, I3), [8, 8, 8])
    q = j.plan()["asks"][0]
    old, s = Screen(j, q), Screen(j, q)
    assert s.shown["split"] == {"label": "These floors are different"}
    s.tap(j, "split")
    assert groups(j) == [["4"], ["5"], ["6"]] and all(x["changed"] == 'Ann said 8". Please check it again.' and x["split"] is None for x in j.screen())
    assert refused(j, old, "slab:10").code == "refresh"
    job(TYPICAL + [arch("9")], I3, j)                                           # new drawings: still apart
    assert groups(j) == [["4"], ["5"], ["6"]]
    Screen(j, j.plan()["asks"][1]).tap(j, "slab:9", n=62)
    assert [a and a["height_in"] for a in j.applied()] == [None, 115.0, None]


# ── a pick that differs from the structural plan ───────────────────────────

SAME = [read("S-205", 10, 3, 4)]
I2 = [iv(2, 3), iv(3, 4)]


def test_the_same_difference_on_the_same_sheet_is_one_question():
    j = one_by_one(job(SAME, I2), [8.5, 8.5])
    assert groups(j) == [["2", "3"]]
    s, = j.screen()
    assert s["conflict"] and s["question"] == 'Floors 2 and 3: S-205 prints a 10" slab. Use 10"?'
    assert s["where"].startswith('Ann answered 8.5" on Dec 21. With 10"') and s["finishes"] == "Until you answer, no wall square feet are shown for floors 2 and 3."
    assert [(o["label"], o["keep"]) for o in s["options"]] == [('Yes, 10" slab', False), ('No, keep 8.5"', True)]
    assert s["changed"] == "" and s["split"] and s["pictures"][0]["sheet"] == "S-205"
    s = Screen(j, j.plan()["asks"][0])
    s.tap(j, next(o["id"] for o in s.shown["options"] if o["keep"]))
    assert [a["height_in"] for a in j.applied()] == [115.5] * 2 and [r["state"] for r in (dh.resolve(q, j.a) for q in j.qs)] == ["decided"] * 2
    s.tap(j, next(o["id"] for o in s.shown["options"] if not o["keep"]), n=61)
    assert [a["height_in"] for a in j.applied()] == [114.0] * 2


def test_the_difference_names_each_person_and_day():
    j = one_by_one(job(SAME, I2), [8.5, 8.5], names=("Ann", "Bo"))
    j.a["old-1"]["answered_at"] = T0 + timedelta(days=1)
    s, = j.screen()
    assert s["where"].startswith('Ann answered 8.5" on Dec 21 for the 2nd floor and Bo answered 8.5" on Dec 22 for the 3rd floor. With 10"'), s["where"]
    assert "For the 3rd floor: Bo" in s["read_note"] and "Ann's answer" in s["read_note"], s["read_note"]


def test_other_differences_stay_one_floor_each():
    assert groups(one_by_one(job(SAME, I2), [8.5, 9])) == [["2"], ["3"]]                                        # another pick
    assert groups(one_by_one(job([read("S-205", 10, 3), read("S-206", 10, 4)], I2), [8.5, 8.5])) == [["2"], ["3"]]    # another sheet
    assert groups(one_by_one(job([read("S-205", 10, 3), read("S-206", 12, 4)], I2), [8.5, 8.5])) == [["2"], ["3"]]    # another figure
    j = one_by_one(job(SAME, I2), [8.5, 8.5])
    Screen(j, j.plan()["asks"][0]).tap(j, "split")
    assert groups(j) == [["2"], ["3"]] and all(s["conflict"] for s in j.screen())


def test_the_drawings_changed_line_is_true_of_every_floor():
    """answered with evidence at 8", then the one sheet prints 10": "now" and "it printed" are said of both"""
    j = job([read("S-205", 8, 3, 4)], I2)
    q = j.plan()["asks"][0]
    j.answer(q, "slab:9", name="Ann")
    Screen(j, next(q for q, _r in j.plan()["answered"] if q["level_token"] == "FLOOR_3")).tap(j, "slab:9", who="Bo")
    job(SAME, I2, j)
    s, = j.screen()
    assert s["question"] == 'Floors 2 and 3: S-205 now prints a 10" slab. Use 10"?'
    assert s["where"].startswith('It printed 8" when Ann answered 9" on Dec 22 for the 2nd floor and Bo answered 9" on Dec 21 for the 3rd floor.'), s["where"]


# ── the property ───────────────────────────────────────────────────────────

def test_property_grouping_storing_and_wording():
    """Random sets, random earlier answers in the shapes the app has stored. The oracle is what each floor was GIVEN, never the
    product's own grouping: two open floors with the same plan or read figure, floor to floor and earlier answer share a question
    and no others do; every person named is named for the floors they answered; one answer lands on every floor and no other."""
    seen = shared = 0
    for seed in range(400):
        R = random.Random(seed)
        ivs = [iv(n, n + 1, R.choice((124, 124, 130))) for n in range(2, 7)]
        recs, look = [arch("8.5")], {}
        for n in range(2, 7):
            kind = R.choice(("typical", "typical", "own", "read"))
            if kind == "own":
                recs.append(unread(f"S-30{n}", n + 1)); look[n] = ("sheet", n)
            elif kind == "read":
                recs.append(read(f"S-30{n}", 8, n + 1)); look[n] = ("read", 8)
            else:
                recs.append(rec("S-300", plan(n + 1), "SLAB THICKNESS AT FLOOR, U.O.N.:", "S-300", bbox=[100, 100, 300, 112]))
                look[n] = ("typical",)
        said = [R.choice((8, 8, 8, 9, None)) for _ in range(5)]
        names = [R.choice(("Ann", "Bo")) for _ in range(5)]
        j = one_by_one(job(recs, ivs), said, names=names)
        # two titles on one typical page id: what covers a floor is that page, so the floors share its picture
        given = {q["level_token"]: (look[i + 2], q["floor_to_floor_in"], said[i]) for i, q in enumerate(j.qs)}
        who = {q["floor"]: (names[i], said[i]) for i, q in enumerate(j.qs)}
        by_key = {dh.floor_key(q): q for q in j.qs}
        where = {}
        for a in j.plan()["asks"]:
            for k in a.get("floor_keys") or [dh.floor_key(a)]:
                assert k not in where
                where[k] = a["id"]
        for k1, q1 in by_key.items():
            for k2, q2 in by_key.items():
                g1, g2 = given[q1["level_token"]], given[q2["level_token"]]
                if k1 in where and k2 in where and k1 < k2:
                    conflict = g1[0][0] == "read" and g1[2] == 9 or g2[0][0] == "read" and g2[2] == 9     # each read plan is its own sheet
                    assert (where[k1] == where[k2]) == (g1 == g2 and not conflict), (seed, g1, g2)
                    shared += where[k1] == where[k2]
        for a in j.plan()["asks"]:
            keys = a.get("floor_keys") or [dh.floor_key(a)]
            s = Screen(j, a)
            people = {who[by_key[k]["floor"]][0] for k in keys if who[by_key[k]["floor"]][1] is not None}
            words = s.shown["changed"] if not a.get("conflict") else s.shown["where"]
            assert {p for p in ("Ann", "Bo") if p in words} == people, (seed, words)
            before = copy.deepcopy((j.a.get(DOC) or {}).get("floors") or [])
            if R.random() < .5:
                s.tap(j, "slab:12", who="Cy")
                after = {e["key"]: e for e in j.a[DOC]["floors"]}
                assert set(after) == {e["key"] for e in before} | set(keys)
                for k in keys:
                    was = who[by_key[k]["floor"]]
                    assert after[k]["picked_slab_in"] == 12.0 and [x["answered_by_name"] for x in after[k].get("replaced") or []] == ([was[0]] if was[1] else [])
                    assert dh.applied(by_key[k], j.a)["height_in"] == by_key[k]["floor_to_floor_in"] - 12
                seen += 1
    assert seen > 300 and shared > 300, (seen, shared)


def test_property_two_people_answer_from_screens_they_opened_earlier():
    """Random earlier answers, two people, screens of any age. A tap is refused only when one of ITS floors was answered or taken
    apart since that screen was opened (never because other floors came to look alike), and a refused tap stores nothing."""
    taken = no = regrouped = 0
    for seed in range(300):
        R = random.Random(seed)
        recs = R.choice((TYPICAL, [read("S-205", 10, 5, 7), arch("8.5")], [read("S-205", 8, 5), read("S-206", 8, 6), unread("S-207", 7)]))
        j = one_by_one(job(recs, I3), [R.choice((8, 8, 9, None)) for _ in range(3)], names=("Ann", "Bo"))
        for i, q in enumerate(j.qs):
            if f"old-{i}" in j.a and R.random() < .3:
                j.a[q["id"]] = dict(j.a.pop(f"old-{i}"), _id=q["id"], answer=dh.NOT_SURE, picked_inches=None)
        held = {}
        for step in range(10):
            person = R.choice(("Cy", "Dee"))
            if person not in held or R.random() < .25:
                shown = j.plan()["asks"] + [q for q, _r in j.plan()["answered"]]
                held[person] = [Screen(j, q) for q in shown]
                continue
            s = R.choice(held[person])
            keys, doc = list(s.shown["floor_revs"]), j.a.get(DOC)
            touched = any(dh.floor_rev(k, dh.floor_entry(k, j.a), doc) != s.shown["floor_revs"][k] for k in keys)
            choice = R.choice(["unsure", "not_sure", "slab:8", "slab:12"] + [o["id"] for o in s.shown["options"]] + (["split"] if s.shown["split"] else []))
            listed = {frozenset(a.get("floor_keys") or [dh.floor_key(a)]) for a in j.plan()["asks"]}
            before = copy.deepcopy(j.a)
            try:
                s.tap(j, choice, who=person, n=60 + step)
            except dh.Refused as e:
                assert touched, (seed, step, e.code, e.message, choice, keys)
                assert j.a == before
                no += 1
                continue
            regrouped += any(set(keys) < x for x in listed)
            taken += 1
            same = {e["key"]: e for e in j.a[DOC]["floors"] if e["key"] not in keys}
            assert same == {e["key"]: e for e in (before.get(DOC) or {}).get("floors") or [] if e["key"] not in keys}
            if choice == "split":
                held = {who: ss for who, ss in held.items() if who != person}
    assert taken > 500 and no > 100 and regrouped > 5, (taken, no, regrouped)


# ── through the app ────────────────────────────────────────────────────────

def _app():
    from tests import test_deck_height_routes as R
    from tests.test_deck_review_1133k import _list, _post
    h = R.Harness()
    h.slabs = list(h.slabs) + [dict(h.slabs[0], sheet_number="S-201.00", sheet_title="2ND FLOOR FRAMING PLAN", page_id="s201")]
    built = R.run(h._build("x"))[0]["questions"]
    group = next(q for q in _list(R, h) if len(q["floor_keys"]) > 1)
    for n, k in enumerate(group["floor_keys"]):
        q = next(x for x in built if dh.floor_key(x) == k)
        h.db[dh.COLLECTION].docs.append({
            "_id": f"old-{n}", "project_id": str(R.PROJ), "answer": dh.PICK, "picked_inches": q["floor_to_floor_in"] - 8, "picked_text": "x",
            "floor_to_floor_in": q["floor_to_floor_in"], "level_token": q["level_token"], "level": q["level"], "floor": q["floor"],
            "answered_by_name": "Ann", "answered_by_role": "Admin", "answered_at": T0 + timedelta(seconds=n)})
    mine = lambda who="admin": [q for q in _list(R, h, who) if set(q["floor_keys"]) & set(group["floor_keys"])]
    return R, h, group["floor_keys"], mine, _post


def test_the_route_stores_every_floor_and_refuses_a_stale_screen_whole():
    R, h, keys, mine, post = _app()
    docs = h.db[dh.COLLECTION].docs
    old = copy.deepcopy(docs)
    q, = mine()
    assert len(keys) == 2 and q["changed"] == 'Ann said 8". Please check it again.'
    assert q["floor_keys"] == keys and q["floor_revs"] == {k: 0 for k in keys}
    first = post(R, h, "admin", q, "slab:9")
    assert first.status_code == 200 and first.json()["floor_revs"] == {k: 1 for k in keys}, first.text
    assert docs[:len(old)] == old and sorted(e["key"] for e in docs[-1]["floors"]) == sorted(keys)
    assert {(e["picked_slab_in"], e["replaced"][0]["answered_by_name"]) for e in docs[-1]["floors"]} == {(9.0, "Ann")}
    held = copy.deepcopy(docs)
    late = post(R, h, "pm_full", q, "slab:12")
    assert late.status_code == 409 and late.json()["code"] == "answered_by_other" and docs == held
    # Back, on the same screen: the answer changes for all of them, and its pictures still open
    back = post(R, h, "admin", dict(q, floor_revs=first.json()["floor_revs"]), "slab:12")
    assert back.status_code == 200 and {(e["picked_slab_in"], e["rev"]) for e in docs[-1]["floors"]} == {(12.0, 2)}


def test_the_route_splits_and_remembers():
    R, h, keys, mine, post = _app()
    q, = mine()
    assert post(R, h, "admin", q, "split").json()["answer"] == "split"
    apart = mine("pm_full")
    assert sorted(x["floor_keys"] for x in apart) == sorted([k] for k in keys)
    assert post(R, h, "pm_full", q, "slab:8").status_code == 409
    r = post(R, h, "pm_full", apart[0], "slab:8")
    assert r.status_code == 200 and set(r.json()["floor_revs"]) == set(apart[0]["floor_keys"])


def test_an_answered_difference_of_several_floors_can_be_opened_again():
    """its pictures come from the floors the answer was sent for, also when the kept figure is one no drawing offers"""
    import server
    for slab in (8.5, 9):
        j = one_by_one(job(SAME + ([arch("8.5")] if slab == 8.5 else []), I2), [slab, slab])
        s = Screen(j, j.plan()["asks"][0])
        s.tap(j, s.shown["options"][0]["id"])
        got = server._deck_rebuild_answered("p", {"answers": j.a, "built": {"questions": j.qs}}, s.q["id"], dh)
        assert got and got["id"] == s.q["id"] and got["options"][0]["facts"], slab
