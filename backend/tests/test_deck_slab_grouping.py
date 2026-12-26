"""Floors that were answered one by one before are asked together again (ruled 2026-12-22: one picture tap per distinct
thickness, never the same look twice). Floors share a question when the source picture, the choices, the proposal and what
their earlier answers SAID are the same; which stored row said it, and when, never keeps them apart. Each floor keeps its own
earlier answer, its own history and its own revision."""
from __future__ import annotations

import copy
import random
import re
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
    was not read, a floor whose structural figure differs from the answer, two floors on one sheet at another floor to floor. The
    same figure read is one question whatever the storey height: a person is asked for a thickness, once."""
    recs = [unread("S-31", 2), read("S-32", 7, 3), read("S-33", 7, 4), unread("S-34", 5, 7), read("S-35", 11, 8),
            read("S-36", 7, 9, 10), arch("9")]
    j = one_by_one(job(recs, [iv(n, n + 1, 130) for n in range(1, 8)] + [iv(8, 9, 110), iv(9, 10, 110)]), [7] * 6 + [9, 7, 7])
    assert sorted(groups(j)) == [["1"], ["2", "3", "8", "9"], ["4", "5", "6"], ["7"]]
    assert all(s["answer"] is None for s in j.screen()) and all(a is None for a in j.applied())     # still nothing settles silently


@pytest.mark.parametrize("said,want", [([8, 8, 9], [["4", "5"], ["6"]]), ([8, 9, 10], [["4"], ["5"], ["6"]]),
                                       ([8, None, 8], [["4", "5", "6"]]), ([8, None, 9], [["4"], ["5"], ["6"]])])
def test_different_earlier_answers_stay_apart(said, want):
    assert groups(one_by_one(job(TYPICAL, I3), said)) == want


def test_a_not_sure_beside_the_same_thickness_is_one_question_that_says_both():
    j = one_by_one(job(TYPICAL, I3), [8, 8, 8])
    j.a["old-1"].update(answer=dh.NOT_SURE, picked_inches=None)
    assert groups(j) == [["4", "5", "6"]]
    assert j.screen()[0]["changed"] == ('For floors 4 and 6: Ann said 8". For the 5th floor: Ann was not sure on Dec 21. Please check it again.')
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
    assert s["rejected"] == '8"' and s["changed"] == 'Ann did not confirm 8".' and "confirmed" not in s["where"]


def revise(j, recs, ivs):
    return job(recs, ivs, j)


@pytest.mark.parametrize("before,choice,said", [
    ([unread("S-204", 4), unread("S-205", 5)], dh.UNSURE, "Ann was not sure on Dec 21. The drawings changed since."),
    ([unread("S-204", 4), read("S-205", 10, 5)], dh.NOT_SURE, 'Ann said 10" was not right. The drawings changed since.'),
    ([unread("S-204", 4), read("S-205", 10, 5)], dh.UNSURE, "Ann was not sure on Dec 21. The drawings changed since.")])
def test_a_not_sure_or_a_no_given_on_older_drawings_is_said_for_its_floor_and_keeps_none_apart(before, choice, said):
    ivs = [iv(3, 4), iv(4, 5)]
    j = job(before + [arch("8.5")], ivs)
    five = next(a for a in j.plan()["asks"] if "FLOOR 4#1" in (a.get("floor_keys") or [dh.floor_key(a)]))
    Screen(j, five).tap(j, choice, who="Ann")
    revise(j, [unread("S-210", 4, 5), arch("8.5")], ivs)
    s, = j.screen()
    assert s["floor_keys"] == ["FLOOR 3#1", "FLOOR 4#1"] and s["changed"] == f"For the 4th floor: {said}" and s["answer"] is None
    Screen(j, j.plan()["asks"][0]).tap(j, "slab:9", who="Bo", n=61)
    assert [a["height_in"] for a in j.applied()] == [115.0] * 2


def test_a_not_sure_that_stands_on_one_floor_only_is_said_for_it():
    """the screen of a slab question shows no other sign of a Not sure, so without the words the two would look the same"""
    j = one_by_one(job(TYPICAL, I3), [8, None, None])
    j.a = {j.qs[0]["id"]: dict(j.a["old-0"], _id=j.qs[0]["id"], answer=dh.NOT_SURE, picked_inches=None)}
    s, = j.screen()
    assert len(s["floor_keys"]) == 3 and s["answer"] is None and s["changed"] == "For the 4th floor: Ann was not sure on Dec 21."
    Screen(j, j.plan()["asks"][0]).tap(j, dh.UNSURE)
    s, = j.screen()
    assert s["answer"] == "not_sure" and s["changed"] == "Bo was not sure on Dec 21."


def test_a_not_sure_on_one_floor_never_hides_what_was_said_on_another():
    j = one_by_one(job(TYPICAL, I3), [8, 8, None])
    j.a["old-1"].update(unsure=True, unsure_by_name="Cy", unsure_at=T0)
    s, = j.screen()
    assert s["changed"] == 'For the 4th floor: Ann said 8". For the 5th floor: Ann said 8" on Dec 21. Cy was not sure. Please check it again.'


def test_a_kept_figure_the_drawings_do_not_offer_is_said_not_dropped():
    ivs = [iv(2, 3)]
    j = job([read("S-203", 8, 3)], ivs)
    Screen(j, j.plan()["asks"][0]).tap(j, "o1", who="Ann")
    revise(j, [unread("S-299", 3), arch("9")], ivs)
    s = Screen(j, j.plan()["asks"][0])
    s.tap(j, next(o["id"] for o in s.shown["options"] if o["keep"]), n=61)
    assert all(a is not None for a in j.applied()) or 'Bo said 8".' in j.screen()[0]["changed"]


def test_whose_no_it_was_is_kept_through_another_persons_not_sure():
    ivs = [iv(2, 3)]
    j = job([read("S-203", 8, 3), arch("8.5")], ivs)
    Screen(j, j.plan()["asks"][0]).tap(j, dh.NOT_SURE, who="Ann")
    ask = Screen(j, j.plan()["asks"][0])
    assert ask.shown["rejected"] == '8"' and ask.shown["changed"] == 'Ann said 8" was not right.'
    ask.tap(j, dh.NOT_SURE, who="Cy", n=61)                                                   # "Not sure" of that screen
    assert j.screen()[0]["changed"] == 'Ann said 8" was not right. Cy was not sure.'
    revise(j, [read("S-203", 12, 3), arch("8.5")], ivs)
    assert j.screen()[0]["changed"] == 'Ann said 8" was not right. Cy was not sure. The drawings changed since.'


TWO = [read("S-202", 8, 3, 4), read("S-302", 10, 3, 4)]


@pytest.mark.parametrize("recs", (TWO, [rec("S-203", "3RD & 4TH FLOOR FRAMING PLANS", f'SLAB THICKNESS AT FLOOR, U.O.N.: {t}"', "S-203", bbox=[x, 100, x + 200, 112])
                                        for t, x in ((8, 100), (10, 900))]))
def test_floors_with_two_printed_figures_are_asked_one_by_one(recs):
    """nothing says which figure is for which floor (one sheet may hold a plan of each): a tap for one floor counts on that floor alone"""
    j = job(recs + [arch("8.5")], [iv(2, 3), iv(3, 4)])
    assert groups(j) == [["2"], ["3"]] == groups(one_by_one(job(recs, [iv(2, 3), iv(3, 4)]), [8, 8]))
    q = j.plan()["asks"][0]
    s = Screen(j, q)
    s.tap(j, next(o["id"] for o in s.shown["options"] if o["label"] == '8" slab'))
    assert [a and a["picked_slab_in"] for a in j.applied()] == [8.0, None] and groups(j) == [["3"]]


def test_the_same_two_figures_on_other_sheets_are_two_questions():
    other = [read("S-202", 8, 3), read("S-302", 10, 3), read("S-203", 8, 4), read("S-303", 10, 4)]
    swapped = [read("S-202", 8, 3), read("S-302", 10, 3), read("S-202", 10, 4), read("S-302", 8, 4)]
    for recs in (other, swapped):
        assert groups(job(recs, [iv(2, 3), iv(3, 4)])) == [["2"], ["3"]]


# ── one look, one question: the source, the storey height, the earlier answer ──

def notes_sheet(text="SLAB THICKNESS AT FLOOR, U.O.N.:"):
    return rec("S-001", "GENERAL NOTES", text, "S-001")


def test_an_unread_line_on_a_notes_sheet_keeps_no_floor_apart():
    """the general sheet is shown on every floor: it is no reason to ask the same picture floor by floor"""
    ivs = [iv(2, 3), iv(3, 4), iv(4, 5)]
    assert groups(job([read("S-203", 8, 3, 5), notes_sheet()], ivs)) == [["2", "3", "4"]]
    assert groups(job([unread("S-203", 3, 5), notes_sheet(), arch("8.5")], ivs)) == [["2", "3", "4"]]
    # a floor's own unread plan still does, whatever the notes sheet says
    assert groups(job([unread("S-203", 3), unread("S-204", 4, 5), notes_sheet(), arch("8.5")], ivs)) == [["2"], ["3", "4"]]
    # ruled: floors no structural sheet says anything for are not one question because their choices match
    assert groups(job([arch("8.5")], ivs)) == [["2"], ["3"], ["4"]]


@pytest.mark.parametrize("line", ("SLAB THICKNESS SEE PLAN", "SLAB THICKNESS AT FLOOR, U.O.N.:"))
def test_a_notes_sheet_joins_no_floors_that_have_no_plan(line):
    """plans for the 2nd and 3rd floors only: a general sheet says nothing of the other floors, so one Yes to the architect's
    figure never counts on all of them (ruled 2026-12-22)"""
    ivs, recs = [iv(n - 1, n) for n in range(2, 8)], [read("S-202", 8, 2), read("S-203", 8, 3), arch("8.5")]
    want = [["1", "2"], ["3"], ["4"], ["5"], ["6"]]
    assert sorted(groups(job(recs, ivs))) == want
    j = job(recs + [notes_sheet(line)], ivs)
    assert sorted(groups(j)) == want
    Screen(j, next(a for a in j.plan()["asks"] if dh.floor_key(j.qs[5]) in a["floor_keys"])).tap(j, "o1")
    assert [a and a["picked_slab_in"] for a in j.applied()] == [None] * 5 + [8.5]


def test_plans_the_app_can_tie_to_no_floor_join_no_floors():
    """each floor has its own plan, under a title the app cannot read and with no note it can read: the architect's figure is asked
    floor by floor"""
    pages = [{"sheet_number": f"S-20{n}", "sheet_title": f"{ORD[n]} FL. FRAMING PLAN", "_id": f"p{n}", "discipline": "ST"} for n in range(2, 6)]
    j = Job().build([arch("8.5")], [iv(n - 1, n) for n in range(2, 6)], pages)
    assert groups(j) == [["1"], ["2"], ["3"], ["4"]]
    assert all("S-203" in s["unread_note"] for s in j.screen())


def test_property_a_notes_sheet_changes_no_grouping():
    """a general sheet is on every floor: with it or without it the same floors are asked together, whatever plans there are"""
    joined = 0
    for seed in range(300):
        R = random.Random(seed)
        n, recs = R.randint(3, 7), []
        for a in range(2, n + 1):
            if R.random() < .6:
                b = R.randint(a, n)
                recs.append((unread(f"S-2{a}{b}", a, b if b > a else None) if R.random() < .4 else
                             read(f"S-2{a}{b}", R.choice((8, 8, 10)), a, b if b > a else None)))
        recs += [TYPICAL_8] * (R.random() < .3) + [arch(R.choice(("8", "8.5")))] * (R.random() < .8)
        if not recs:
            continue
        ivs = [iv(x - 1, x) for x in range(2, n + 1)]
        before, after = sorted(groups(job(recs, ivs))), sorted(groups(job(recs + [notes_sheet()], ivs)))
        assert after == before, seed
        joined += any(len(g) > 1 for g in before)
    assert joined > 100


@pytest.mark.parametrize("recs,floors", (
    ([read("S-203", 8, 3, 4), read("S-203", 10, 3, 4)], "this floor"),
    ([read("S-202", 8, 3, 4), read("S-303", 10, 3, 4)], "this floor"),
    ([rec("S-210", "TYPICAL FLOOR FRAMING PLAN", f'SLAB THICKNESS AT FLOOR, U.O.N.: {t}"', "S-210") for t in (8, 10)]
     + [read("S-202", 8, 2)], "these floors")))
def test_two_printed_figures_are_not_told_as_the_one_in_the_yellow_box(recs, floors):
    """the first picture's box is on one of them only"""
    for s in [x for x in job(recs, [iv(1, 2)] * (len(recs) == 3) + [iv(2, 3), iv(3, 4)]).screen() if len(x["options"]) > 1]:
        assert len(s["pictures"]) == 2 and s["help"].startswith(f"Look at each picture, then tap the thickness for {floors}."), s["help"]
    s, = job([read("S-203", 8, 3, 4), arch("9")], [iv(2, 3), iv(3, 4)]).screen()
    assert s["help"].startswith("Look at the yellow box.")


def test_a_taller_storey_is_no_question_of_its_own():
    """a person confirms a THICKNESS: one tap for the typical plan, and every floor's walls come from its own floor to floor"""
    ivs = [iv(2, 3, 144), iv(3, 4), iv(4, 5)]
    j = job([read("S-203", 8, 3, 5), arch("9")], ivs)
    s, = j.screen()
    assert s["where"] == ("Then the full-height walls are 11'-4\" on the 2nd floor and 9'-8\" on floors 3 and 4. "
                          "Nothing is counted until you confirm it.")
    assert s["other"]["floor_to_floor_in"] == 124 and [h["floors"] for h in s["other"]["heights"]] == ["the 2nd floor", "floors 3 and 4"]
    for choice in ("o1", "slab:8", next(o["id"] for o in s["options"] if not o["proposed"])):
        k = copy.deepcopy(j)
        Screen(k, k.plan()["asks"][0]).tap(k, choice)
        t = 9 if choice not in ("o1", "slab:8") else 8
        assert [a["height_in"] for a in k.applied()] == [144.0 - t, 124.0 - t, 124.0 - t] and not k.plan()["asks"], choice
    # the ask after a No, a difference and a kept figure say each floor's own walls too
    Screen(j, j.plan()["asks"][0]).tap(j, dh.NOT_SURE)
    s, = j.screen()
    assert s["options"][0]["detail"] == "S-203. Walls would be 11'-4\" on the 2nd floor and 9'-8\" on floors 3 and 4."
    j = one_by_one(job([read("S-203", 10, 3, 5)], ivs), [8, 8, 8])
    s, = j.screen()
    assert s["conflict"] and "11'-2\" on the 2nd floor and 9'-6\" on floors 3 and 4" in s["where"]
    Screen(j, j.plan()["asks"][0]).tap(j, next(o["id"] for o in s["options"] if o["keep"]))
    assert [a["height_in"] for a in j.applied()] == [136.0, 116.0, 116.0]
    # more than three heights: the lowest and the tallest
    s, = job([read("S-203", 8, 3, 7)], [iv(n, n + 1, 120 + 6 * n) for n in range(2, 7)]).screen()
    assert "walls are 10'-4\" to 12'-4\", by floor." in s["where"]


def test_a_floor_nobody_answered_is_asked_with_the_ones_that_were():
    j = one_by_one(job(TYPICAL, I3), [8, None, 8])
    s, = j.screen()
    assert s["changed"] == 'For floors 4 and 6: Ann said 8". Please check it again.'
    Screen(j, j.plan()["asks"][0]).tap(j, "slab:9")
    assert [a["height_in"] for a in j.applied()] == [115.0] * 3
    # with a Keep button on the others' screen, that floor has nothing to keep: asked apart
    j = one_by_one(job(TYPICAL, I3), [8, None, 8])
    j.a["old-0"]["entered"] = j.a["old-2"]["entered"] = True
    assert groups(j) == [["4", "6"], ["5"]]


# ── an answer that was given is not asked again ────────────────────────────

def test_a_figure_kept_in_the_app_of_today_counts():
    """the live app stores a Keep as the button that was tapped, with no word of its own"""
    ivs = [iv(2, 3)]
    j = job([read("S-203", 8, 3)], ivs)
    Screen(j, j.plan()["asks"][0]).tap(j, "o1", who="Ann")
    revise(j, [unread("S-299", 3), arch("9")], ivs)
    s = Screen(j, j.plan()["asks"][0])
    s.tap(j, keep_of(s)["id"], n=61)
    e, = j.a[DOC]["floors"]
    e.pop("kept"), e.pop("kept_from")
    assert e["choice"] == "kept:8" and [a and a["height_in"] for a in j.applied()] == [116.0] and not j.plan()["asks"]
    assert dh.provenance(j.applied()[0]).startswith('Bo kept the 8" chosen before (')
    # a Not sure on it, and it is still a kept one: Keep is offered again
    Screen(j, j.plan()["answered"][0][0]).tap(j, dh.UNSURE, who="Cy", n=62)
    assert j.applied() == [None] and keep_of(Screen(j, j.plan()["asks"][0]))["label"] == 'Keep 8"'


def test_the_architects_button_is_an_answer_and_is_listed_as_a_contradiction():
    from lib import plan_disagree as D
    recs = [read("S-203", 8, 3, 4), arch("9")]
    j = job(recs, I2)
    s = Screen(j, j.plan()["asks"][0])
    other = next(o for o in s.shown["options"] if not o["proposed"])
    assert "Architect's A-601" in other["detail"]
    s.tap(j, other["id"], who="Bo")
    assert [a and a["height_in"] for a in j.applied()] == [115.0] * 2 and not j.plan()["asks"]
    levels = {"sheet": "A-301", "title": "S", "levels": [], "intervals": I2, "proof": True}
    assert any("Bo" in str(x) and 'S-203' in str(x) for x in D.slab_findings(levels, dh.slab_facts(recs), j.qs, j.a))
    # the structural plan changes: it is asked again
    revise(j, [read("S-203", 10, 3, 4), arch("9")], I2)
    assert j.applied() == [None] * 2 and j.screen()[0]["conflict"]


def test_a_saved_answer_reads_as_saved():
    j = job([read("S-203", 8, 3, 4)], I2)
    Screen(j, j.plan()["asks"][0]).tap(j, "o1")
    for q, _r in j.plan()["answered"]:
        s = dh.person_question(q, j.a)
        assert s["answer"] == "yes" and s["where"] == 'Saved: 8" slab (Bo, Dec 21). The full-height walls are 9\'-8".', s["where"]
        assert s["finishes"] == "" and s["help"] == "This is saved. To change it, tap another answer." and s["changed"] == ""


# ── the sentence ───────────────────────────────────────────────────────────

def test_nobody_is_told_you_said():
    """the person who reads the screen is often not the one who answered: every earlier answer has its own person's name"""
    j = job([read("S-203", 8, 3, 4), arch("8.5")], I2)
    Screen(j, j.plan()["asks"][0]).tap(j, dh.NOT_SURE, who="Ann")
    s, = j.screen()
    assert s["changed"] == 'Ann said 8" was not right.' and s["rejected"] == '8"'
    Screen(j, j.plan()["asks"][0]).tap(j, "o1", who="Bo", n=61)
    Screen(j, j.plan()["asks"][0] if j.plan()["asks"] else j.plan()["answered"][0][0]).tap(j, dh.UNSURE, who="Cy", n=62)
    revise(j, [unread("S-299", 3, 4), arch("9")], I2)
    for s in j.screen():
        text = " ".join([s["where"], s["changed"], s["why"], s["read_note"]] + [f'{o["source"]} {o["detail"]}' for o in s["options"]])
        assert not re.search(r"\byou (said|answered|chose)|\byour (earlier )?answer", text, re.I), text


def test_yes_and_then_no_is_said_once():
    j = job([read("S-203", 8, 3)], [iv(2, 3)])
    s = Screen(j, j.plan()["asks"][0])
    s.tap(j, "o1", who="Ann"), s.tap(j, dh.NOT_SURE, who="Ann", n=61)
    s, = j.screen()
    assert (s["where"] + s["changed"]).count("was not right") == 1 and s["where"] == 'S-203 prints 8".'


def test_people_who_said_the_same_are_named_together():
    j = one_by_one(job(TYPICAL, I3), [8, 8, 8], names=("Ann Lee", "Bo Diaz", "Cy Ray"))
    assert j.screen()[0]["changed"] == 'Ann Lee, Bo Diaz and Cy Ray said 8". Please check it again.'


def test_the_refusal_names_every_floor_somebody_answered():
    j = job([read("S-203", 8, 3, 5)], [iv(2, 3), iv(3, 4), iv(4, 5)])
    old, s = Screen(j, j.plan()["asks"][0]), Screen(j, j.plan()["asks"][0])
    s.tap(j, "o1", who="Bo")
    assert refused(j, old, "slab:9").message == 'Someone else just answered this, so your answer was not saved. Bo chose 8" slab for floors 2 to 4.'
    Screen(j, next(q for q, _r in j.plan()["answered"] if q["level_token"] == "FLOOR_4")).tap(j, "slab:9", who="Cy", n=61)
    assert refused(j, old, "slab:9").message == ('Someone else just answered this, so your answer was not saved. Bo chose 8" slab for floors 2 and 3. '
                                                 'Cy chose 9" slab for the 4th floor.')


def test_a_refusal_on_a_screen_that_refreshes_itself_does_not_ask_to_reopen_it():
    j = job([read("S-203", 8, 3, 4)], I2)
    old, s = Screen(j, j.plan()["asks"][0]), Screen(j, j.plan()["asks"][0])
    s.tap(j, "split", who="Bo")
    e = refused(j, old, "o1")
    assert e.code == "refresh" and e.message == ('Bo tapped "These floors are different", so each floor is its own question now. '
                                                 "Your answer was not saved. Look at the question again.")
    j = one_by_one(job(TYPICAL, I3), [8, 8, 8])
    e = refused(j, Screen(j, dh.group_question("p", [j.qs[1]])), "slab:10")
    assert e.code == "refresh" and "reopen" not in e.message and "was not saved" in e.message


def test_two_floors_and_a_third_are_listed_with_commas():
    f = lambda *ns: dh.floors_phrase([{"floor": f"{n}{'rd' if n == 3 else 'th'} floor", "level_token": f"FLOOR_{n}"} for n in ns])
    assert (f(3, 4, 7), f(3, 4), f(3, 4, 5, 7), f(3)) == ("floors 3, 4 and 7", "floors 3 and 4", "floors 3 to 5 and 7", "the 3rd floor")


def test_every_picture_says_which_floors_it_is_for():
    j = job([read("S-203", 8, 3), read("S-204", 8, 4)], I2)
    s, = j.screen()
    assert [(p["sheet"], p["floors"]) for p in s["pictures"]] == [("S-203", "the 2nd floor"), ("S-204", "the 3rd floor")]
    assert s["help"].startswith("Each sheet is for its own floors.")
    # a long list of sheets does not push the answers off a phone: the heading counts them, three are pictured, the words name the rest
    s, = job([read(f"S-20{n}", 8, n) for n in range(3, 8)], [iv(n, n + 1) for n in range(2, 7)]).screen()
    assert s["question"] == 'Floors 2 to 6: 8" slab, read from 5 sheets. Correct?' and len(s["pictures"]) == 3
    assert "S-206" in s["help"] and "S-207" in s["help"] and "not pictured" in s["help"], s["help"]
    s, = job([read("S-203", 8, 3, 4)], I2).screen()
    assert [p["floors"] for p in s["pictures"]] == [""] and s["help"].startswith("Look at the yellow box.")

def test_the_sentence_is_true_of_every_floor_in_the_question():
    j = one_by_one(job(TYPICAL, I3), [8, 8, 8])
    s, = j.screen()
    assert s["question"].startswith("Floors 4 to 6: ") and s["changed"] == 'Ann said 8". Please check it again.'
    j = one_by_one(job(TYPICAL, I3), [8, 8, 8], names=("Ann", "Bo", "Ann"))
    s, = j.screen()
    assert s["changed"] == 'Ann and Bo said 8". Please check it again.'


def test_what_changed_is_said_for_the_floors_it_changed_for():
    """each floor was answered on its own plan; one plan now covers both, and only one floor's own sheet had a figure"""
    j = job([unread("S-203", 3), read("S-204", 12, 4)], [iv(2, 3), iv(3, 4)])
    for a in list(j.plan()["asks"]):
        j.answer(a, "slab:9")
    job([unread("S-210", 3, 4)], [iv(2, 3), iv(3, 4)], j)
    assert groups(j) == [["2", "3"]]
    said = j.screen()[0]["changed"]
    assert "For the 3rd floor: " in said and 'The drawings no longer give 12".' in said.split("For the 3rd floor: ")[1], said
    assert '12"' not in said.split("For the 3rd floor: ")[0], said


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
    assert e.code == "answered_by_other" and 'Cy chose 12" slab for the 5th floor' in e.message
    assert refused(j, theirs, "split").code == "answered_by_other"


def test_a_one_floor_screen_of_before_is_refused_once_the_floors_are_asked_together():
    j = one_by_one(job(TYPICAL, I3), [8, 8, 8])
    old = Screen(j, dh.group_question("p", [j.qs[1]]))
    assert refused(j, old, "slab:10").code == "refresh"


def said_no(j, n, who="Ann"):
    """an earlier version's No to the one figure of floor n"""
    a = dh.make_answer("p", "c", dict(dh.group_question("p", [j.qs[n]]), rejected_slab_in=j.qs[n]["options"][0]["slab_in"]), dh.NOT_SURE,
                       user_id=who, name=who, role="admin", now=T0)
    j.a[a["_id"]] = a


def opened(j, s):
    """the pictures of a screen, through the lookup the picture route uses: None when it answers 404"""
    import server
    q = server._deck_question_by_id("p", {"answers": j.a, "built": {"questions": j.qs}}, s.q["id"], dh)
    if q is None:
        return None
    lists = {"unread": q.get("unread_structural") or [], "note": dh._listed(q.get("unread_structural") or [], q.get("other_notes") or [])}
    return [str((q["options"][p["n"]]["facts"][p["k"]] if p["part"] == "slab" else lists[p["part"]][p["n"]])["sheet"]) for p in s.shown["pictures"]]


def test_a_question_on_screen_still_opens_and_takes_its_answer_when_a_later_answer_makes_another_floor_look_like_it():
    """a No was given for 4 before; 5 and 6 were never answered. A No on 5 and 6 makes the three alike, and the question about 4
    is still on the same person's screen: nobody touched 4, so its pictures open and its answer is taken."""
    j = job(TYPICAL, I3)
    said_no(j, 0)
    four, rest = (Screen(j, a) for a in sorted(j.plan()["asks"], key=lambda a: len(a["floor_keys"])))
    assert len(rest.shown["floor_keys"]) == 2 and opened(j, four)
    rest.tap(j, dh.NOT_SURE)
    assert groups(j) == [["4", "5", "6"]] and four.q["id"] not in [a["id"] for a in j.plan()["asks"]]
    assert opened(j, four) == [p["sheet"] for p in four.shown["pictures"]] != []
    four.tap(j, "slab:10", n=61)
    assert [a and a["height_in"] for a in j.applied()] == [114.0, None, None]
    assert opened(j, four) == [p["sheet"] for p in four.shown["pictures"]]


def test_a_difference_opens_too_after_another_floor_joined_it():
    """both floors' picks differ from the sheet; floor 3's becomes the same as floor 2's"""
    j = one_by_one(job(SAME, I2), [8.5, 9])
    two = next(Screen(j, a) for a in j.plan()["asks"] if dh.floor_key(a) == "FLOOR 2#1")
    three = next(Screen(j, a) for a in j.plan()["asks"] if dh.floor_key(a) == "FLOOR 3#1")
    three.tap(j, "slab:8.5")                                                     # stands: kept after seeing both
    j.a[DOC]["floors"][0].update(against_structural_slab_in=None)                # as a row that never saw the sheet
    assert groups(j) == [["2", "3"]] and opened(j, two) == [p["sheet"] for p in two.shown["pictures"]] != []
    two.tap(j, "slab:10", n=61)
    assert [a and a["height_in"] for a in j.applied()] == [114.0, None]


def test_a_floor_changed_from_the_list_still_opens_when_its_answer_becomes_a_not_sure():
    j = job([read("S-203", 8, 3)], [iv(2, 3)])
    Screen(j, j.plan()["asks"][0]).tap(j, "o1")
    s = Screen(j, j.plan()["answered"][0][0])
    s.tap(j, dh.UNSURE, n=61)
    assert opened(j, s) == ["S-203"]
    s.tap(j, "slab:9", n=62)
    assert j.a[DOC]["floors"][0]["picked_slab_in"] == 9.0


# ── Keep, and a Not sure beside an earlier thickness ───────────────────────

def two_architects(first, sheet=None):
    """floors 4 and 5 under one framing plan that was not read; the architect's two assemblies print `first` and 9"."""
    return [sheet or unread("S-204", 4, 5), dict(arch(first), page_id="a1"), dict(arch("9"), page_id="a2", sheet_number="A-602")]


I45 = [iv(3, 4), iv(4, 5)]


def typed_and_tapped(first="8"):
    """both floors answered 8" with the button by Bo, then the 3rd floor typed as 8" by Ann"""
    j = job(two_architects(first), I45)
    q = j.plan()["asks"][0]
    Screen(j, q).tap(j, next(o["id"] for o in q["options"] if o["slab_in"] == 8), who="Bo")
    Screen(j, j.plan()["answered"][0][0]).tap(j, "slab:8", who="Ann", n=61)
    return j


def keep_of(s):
    return next((o for o in s.shown["options"] if o["keep"]), None)


def test_a_figure_kept_for_two_floors_counts_on_both():
    """one floor's figure was typed, the other's tapped on a button; the drawings no longer print it"""
    j = revise(typed_and_tapped(), two_architects("8.5"), I45)
    s = Screen(j, j.plan()["asks"][0])
    assert len(s.shown["floor_keys"]) == 2 and keep_of(s)["label"] == 'Keep 8"'
    s.tap(j, keep_of(s)["id"], who="Cy", n=62)
    assert [a and a["height_in"] for a in j.applied()] == [116.0] * 2 and not j.plan()["asks"]
    was_typed, was_tapped = (dh.provenance(a) for a in j.applied())
    assert was_typed.startswith('Cy kept the 8" Ann entered (') and was_tapped.startswith('Cy kept the 8" Bo chose ('), was_tapped
    assert "drawings' options" not in was_tapped and "entered" not in was_tapped + j.applied()[1]["cite"]
    # it is listed as answered, its button is the one picked, and a retry changes nothing
    one = dh.person_question(j.plan()["answered"][1][0], j.a)
    assert one["answer"] == "yes" and one["picked_option"] == "kept:8"
    # the drawings change again: asked again, with Keep, and whose figure it was is still known
    revise(j, two_architects("10"), I45)
    assert j.applied() == [None] * 2
    s = Screen(j, j.plan()["asks"][0])
    s.tap(j, keep_of(s)["id"], who="Dee", n=63)
    assert dh.provenance(j.applied()[1]).startswith('Dee kept the 8" Bo chose (')
    # Back, to another figure and to the kept one again
    s.tap(j, "slab:12", who="Dee", n=64)
    s.tap(j, "kept:8", who="Dee", n=65)
    assert [a["height_in"] for a in j.applied()] == [116.0] * 2 and dh.provenance(j.applied()[1]).startswith('Dee kept the 8" Bo chose (')


def test_a_kept_figure_stands_when_the_sheet_it_was_read_on_is_gone():
    ivs = [iv(2, 3)]
    j = job([read("S-203", 8, 3)], ivs)
    Screen(j, j.plan()["asks"][0]).tap(j, "o1", who="Ann")
    revise(j, [unread("S-299", 3), arch("9")], ivs)
    s = Screen(j, j.plan()["asks"][0])
    s.tap(j, keep_of(s)["id"], n=61)
    assert [a["height_in"] for a in j.applied()] == [116.0] and not j.plan()["asks"]


def test_a_kept_figure_the_architect_does_not_print_is_listed_for_every_floor():
    from lib import plan_disagree as D
    j = revise(typed_and_tapped(), two_architects("8.5"), I45)
    s = Screen(j, j.plan()["asks"][0])
    s.tap(j, keep_of(s)["id"], who="Cy", n=62)
    levels = {"sheet": "A-301", "title": "S", "levels": [], "intervals": I45, "proof": True}
    found, = [x for x in D.slab_findings(levels, dh.slab_facts(two_architects("8.5")), j.qs, j.a) if "Cy kept" in str(x)]
    assert "FLOOR_4" in found["subject"] and "FLOOR_5" in found["subject"] and 'The architect prints 8.5"' in str(found), found


def conflict_not_sure(j, n, who="Cy"):
    """an earlier version's Not sure on a structural figure that differed from the pick: its own row, which withdraws nothing"""
    q = j.qs[n]
    j.a[f"cns-{n}"] = {"_id": f"cns-{n}", "answer": dh.NOT_SURE, "against_structural_in": q["floor_to_floor_in"] - 10,
                       "floor_to_floor_in": q["floor_to_floor_in"], "level_token": q["level_token"], "floor": q["floor"],
                       "answered_by_name": who, "answered_at": T0 + timedelta(days=2), "updated_at": T0 + timedelta(days=2)}


def test_an_earlier_thickness_is_said_beside_a_not_sure_that_did_not_withdraw_it():
    j = one_by_one(job(two_architects("8.5"), I45), [8, None])
    conflict_not_sure(j, 0), conflict_not_sure(j, 1)
    s, = j.screen()
    assert s["changed"] == ('For the 3rd floor: Ann said 8" on Dec 21. Cy was not sure on Dec 23. For the 4th floor: Cy was not sure on Dec 23. '
                            "Please check it again.")
    j = one_by_one(job(two_architects("8.5"), I45), [8, 8], names=("Ann", "Bo"))
    conflict_not_sure(j, 1)
    s, = j.screen()
    assert s["changed"] == ('For the 3rd floor: Ann said 8". '
                            'For the 4th floor: Bo said 8" on Dec 21. Cy was not sure on Dec 23. Please check it again.')
    # on the screen that still holds the pick against the structural figure, that screen says the pick itself
    j = one_by_one(job(SAME, I2), [8.5, 8.5])
    conflict_not_sure(j, 0)
    two = next(s for s in j.screen() if "FLOOR 2#1" in s["floor_keys"])
    assert two["conflict"] and 'Ann answered 8.5"' in two["where"]


def test_an_earlier_answer_that_gives_no_thickness_is_not_hidden_by_a_not_sure():
    j = one_by_one(job(two_architects("8.5"), I45), [8, None])
    j.a["old-0"].update(floor_to_floor_in=None)
    conflict_not_sure(j, 0), conflict_not_sure(j, 1)
    s, = j.screen()
    assert s["changed"] == ("For the 3rd floor: Ann answered on Dec 21, but that answer could not be read. Cy was not sure on Dec 23. "
                            "For the 4th floor: Cy was not sure on Dec 23. Please check it again.")


def test_property_a_thickness_tapped_counts_on_every_floor_and_an_earlier_one_is_always_said():
    """Random answers of every stored kind, the architect's and the structural figures revised in between. Whatever thickness a
    person taps, Keep included, stands on every floor of that screen; and each floor's earlier thickness is on the screen, with
    the name, until somebody replaces it."""
    kept = mixed = said = 0
    for seed in range(120):
        R = random.Random(seed)

        def drawn():
            t = R.random()
            sheet = unread("S-204", 4, 6) if t < .6 else read("S-204", R.choice((8, 10)), 4, 6) if t < .85 else unread("S-299", 4, 6)
            return two_architects(R.choice(("8", "8.5", "10")), sheet)
        ivs = I45 + [iv(5, 6)]
        j = one_by_one(job(drawn(), ivs), [R.choice((8, 8, 9, None)) for _ in range(3)], names=("Ann", "Bo"))
        for n in range(3):
            if R.random() < .4:
                conflict_not_sure(j, n)
        for step in range(8):
            if R.random() < .5:
                job(drawn(), ivs, j)
            floors = {dh.floor_key(q): q for q in j.qs}
            for a in j.plan()["asks"]:
                s = dh.person_question(a, j.a)
                shown = s["changed"] + s["where"]
                for k in s["floor_keys"]:
                    p = dh.prior_pick(floors[k], j.a)
                    if p:
                        t = dh._in(p["picked_slab_in"])
                        who = p["answered_by_name"]
                        both = any(who in m for m in re.findall(rf"((?:\w+, )*\w+ and \w+) said {re.escape(t)}", shown))
                        assert (both or any(f"{who} {verb} {t}" in shown for verb in ("said", "answered", "entered", "chose"))
                                or f"It printed {t} when {who} answered" in shown), (seed, step, k, t, shown)
                        said += 1
            open_ = j.plan()["asks"] + [q for q, _r in j.plan()["answered"]]
            s = Screen(j, R.choice(open_))
            keep = keep_of(s)
            typed = [bool((dh.prior_pick(floors[k], j.a) or {}).get("entered")) for k in s.shown["floor_keys"]]
            choice = keep["id"] if keep and R.random() < .7 else R.choice(["unsure", "slab:8", "slab:12"] + [o["id"] for o in s.shown["options"]])
            s.tap(j, choice, who=R.choice(("Cy", "Dee")), n=60 + step)
            if choice != "unsure":                         # an architect's button too: the screen showed the structural figure
                assert all(dh.applied(floors[k], j.a) for k in s.shown["floor_keys"]), (seed, step, choice, s.shown["floor_keys"])
            kept += choice.startswith("kept:")
            mixed += choice.startswith("kept:") and any(typed) and not all(typed)
    assert kept > 60 and mixed > 3 and said > 500, (kept, mixed, said)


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
    assert groups(one_by_one(job([read("S-205", 10, 3), read("S-206", 10, 4)], I2), [8.5, 8.5])) == [["2", "3"]]      # ruled: one thickness, one tap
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
    product's own grouping: two open floors with the same plan or read figure share a question, whatever their storey heights, unless
    people said different thicknesses for floors that look the same; every person named is named for the floors they answered; one answer lands on every floor and no other."""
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
                    differs = lambda g: g[0][0] == "read" and g[2] == 9
                    conflict = differs(g1) != differs(g2)               # against the plans or not; the same figure is one question
                    alike = [given[by_key[k]["level_token"]][2] for k in where if given[by_key[k]["level_token"]][0] == g1[0]
                             and not (g1[0][0] == "read" and given[by_key[k]["level_token"]][2] == 9)]
                    one = len({x for x in alike if x is not None}) == 1 or g1[2] == g2[2]
                    assert (where[k1] == where[k2]) == (g1[0] == g2[0] and one and not conflict), (seed, g1, g2)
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
            if R.random() < .25 and len(q["options"]) == 1:
                j.a.pop(f"old-{i}", None)
                said_no(j, i)
            elif f"old-{i}" in j.a and R.random() < .3:
                j.a[q["id"]] = dict(j.a.pop(f"old-{i}"), _id=q["id"], answer=dh.NOT_SURE, picked_inches=None)
        held = {}
        for step in range(10):
            person = R.choice(("Cy", "Dee"))
            if person not in held or R.random() < .25:
                shown = dh.shown_questions(j.plan()) + [q for q, _r in j.plan()["answered"]]
                held[person] = [Screen(j, q) for q in shown]
                continue
            s = R.choice(held[person])
            keys, doc = list(s.shown["floor_revs"]), j.a.get(DOC)
            touched = any(dh.floor_rev(k, dh.floor_entry(k, j.a), doc) != s.shown["floor_revs"][k] for k in keys)
            choice = R.choice(["unsure", "not_sure", "slab:8", "slab:12"] + [o["id"] for o in s.shown["options"]] + (["split"] if s.shown["split"] else []))
            listed = {frozenset(a.get("floor_keys") or [dh.floor_key(a)]) for a in j.plan()["asks"]}
            before = copy.deepcopy(j.a)
            if not touched:                                # what can be answered can be looked at
                assert opened(j, s) == [p["sheet"] for p in s.shown["pictures"]], (seed, step, keys)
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


def test_property_no_look_is_asked_twice_whatever_was_said_before():
    """Random drawings, answers of every kind, the drawings revised in between. Two questions never look the same: the person sees
    the words, the buttons and the pictures, and floors one structural source covers are apart only for what is said there."""
    def drawn(R):
        out = [arch("8.5")] if R.random() < .7 else []
        for a, b in R.choice((((3, 5), (6, 7)), ((3, 4), (5, 7)), ((3, 3), (4, 7)), ((3, 7),))):
            kind = R.choice(("unread", "read", "two"))
            if kind == "unread":
                out.append(unread(f"S-2{a:02d}", a, b if b > a else None))
            else:
                out.append(read(f"S-2{a:02d}", R.choice((8, 10)), a, b if b > a else None))
                if kind == "two":
                    out.append(read(f"S-3{a:02d}", 12, a, b if b > a else None))
        return out
    ivs, pairs, words = [iv(n, n + 1) for n in range(2, 7)], 0, 0
    for seed in range(250):
        R = random.Random(seed)
        j = one_by_one(job(drawn(R), ivs), [R.choice((8, 9, None, None)) for _ in range(5)], names=("Ann", "Bo"))
        for i, q in enumerate(j.qs):
            if R.random() < .3:
                j.a.pop(f"old-{i}", None)
                _id = R.choice((f"old-{i}", q["id"]))          # the floor's own question id: it stands on today's drawings
                j.a[_id] = {"_id": _id, "answer": dh.NOT_SURE, "level_token": q["level_token"], "floor": q["floor"],
                            "answered_by_name": "Cy", "answered_at": T0, "updated_at": T0, "rejected_slab_in": R.choice((None, 8.0, 10.0))}
        for step in range(6):
            if R.random() < .35:
                job(drawn(R), ivs, j)
            split = set((j.a.get(DOC) or {}).get("split") or [])
            looks = {}
            for a in j.plan()["asks"]:
                s = dh.person_question(a, j.a)
                look = (s["question"].split(":", 1)[1], s["where"], s["changed"], s["read_note"], tuple((o["label"], o["detail"]) for o in s["options"]),
                        tuple((p["sheet"], p["part"]) for p in s["pictures"]))
                two = {dh.floor_key(q) for q in j.qs if len({x["slab_in"] for x in q["struct"]}) > 1}       # two printed figures: floor by floor
                if not set(s["floor_keys"]) & (split | two):
                    assert look not in looks, (seed, step, looks[look], s["floor_keys"], look)
                    looks[look] = s["floor_keys"]
                words += "The drawings changed since." in s["changed"]
                pairs += 1
            if j.plan()["asks"]:
                s = Screen(j, R.choice(j.plan()["asks"]))
                s.tap(j, R.choice(["unsure", "not_sure", "not_sure", "slab:8", "slab:12"] + (["split"] if s.shown["split"] and R.random() < .2 else [])), n=60 + step)
    assert pairs > 2000 and words > 50, (pairs, words)


# ── what a person tapped is what is told ───────────────────────────────────

def seen_only(sheet, a, inches):
    """a framing plan whose slab note was not read, with another figure printed near it: 'It could be 12"' and no No button"""
    return [unread(sheet, a), rec(sheet, plan(a), f'{inches}" AT CORE ONLY', sheet, bbox=[100, 116, 250, 128])]


def not_sure_as_the_app_sends_it(s):
    """'Not sure' beside a No button sends 'unsure', else 'not_sure' (or 'unsure' once a thickness was saved)"""
    return dh.UNSURE if s.shown["one_figure"] or s.shown["answer"] == "yes" else dh.NOT_SURE


def test_a_not_sure_where_there_is_no_no_button_turns_nothing_down():
    ivs = [iv(2, 3)]
    j = job(seen_only("S-203", 3, 12), ivs)
    s = Screen(j, j.plan()["asks"][0])
    assert [o["label"] for o in s.shown["options"]] == ['It could be 12" (seen near the note)'] and "no" not in s.shown["buttons"]
    s.tap(j, not_sure_as_the_app_sends_it(s), who="Cy")
    e, = rows(j).values()
    assert e["rejected_slab_in"] is None and e["tapped"] == "not_sure" and e["no_button"] is False
    again, = j.screen()
    assert again["rejected"] is None and "was not right" not in again["where"] and again["changed"] == "Cy was not sure on Dec 21."
    revise(j, [read("S-203", 8, 3)], ivs)
    assert j.screen()[0]["changed"] == "Cy was not sure on Dec 21. The drawings changed since."
    assert j.applied() == [None]


def test_a_no_after_a_thickness_is_told_as_a_no():
    """opened again from the list of answers: the No is told with the name and the figure, also after floors were taken apart"""
    j = job([read("S-203", 8, 3)], [iv(2, 3)])
    Screen(j, j.plan()["asks"][0]).tap(j, "o1", who="Ann")
    s = Screen(j, j.plan()["answered"][0][0])
    assert "no" in s.shown["buttons"]
    s.tap(j, dh.NOT_SURE, who="Bo", n=61)
    e, = rows(j).values()
    assert e["tapped"] == "no" and e["no_button"] is True and e["rejected_slab_in"] == 8.0
    assert dh.answer_words(e) == 'Bo said 8" was not right for the 2nd floor.'
    assert j.screen()[0]["changed"] == 'Ann said 8" on Dec 21. Bo said 8" was not right.'
    ask = Screen(j, j.plan()["asks"][0])
    ask.tap(j, not_sure_as_the_app_sends_it(ask), who="Cy", n=62)
    assert j.screen()[0]["changed"] == 'Ann said 8" on Dec 21. Bo said 8" was not right. Cy was not sure.'
    assert rows(j)["2"]["tapped"] == "not_sure" and dh.answer_words(rows(j)["2"]) == "Cy answered Not sure for the 2nd floor."
    assert j.applied() == [None]


@pytest.mark.parametrize("opened_before_the_echo", [False, True])
def test_back_on_a_screen_with_a_no_button_and_a_no_is_a_no(opened_before_the_echo):
    """another thickness was typed first: the floor's question, opened now, has two choices and no No button; this screen has it"""
    j = job([read("S-203", 8, 3)], [iv(2, 3)])
    s = Screen(j, j.plan()["asks"][0])
    if opened_before_the_echo:                                     # a screen opened before the app echoed its No button
        s.shown["evidence"] = s.shown["evidence"].split(":")[0]
    else:
        s.tap(j, "o1", who="Ann")
        s = Screen(j, j.plan()["answered"][0][0])                  # opened from the list of answers: the floor's own question
    s.tap(j, "slab:9", who="Cy", n=61)
    s.tap(j, dh.NOT_SURE, who="Cy", n=62)
    assert 'Cy said 9" on Dec 21. Cy said 8" was not right.' in j.screen()[0]["changed"] and rows(j)["2"]["tapped"] == "no"
    s.tap(j, dh.UNSURE, who="Cy", n=63)
    assert j.screen()[0]["changed"].endswith("Cy was not sure.") and rows(j)["2"]["tapped"] == "not_sure"


def test_a_no_is_still_told_after_these_floors_are_different():
    j = job([read("S-203", 8, 3, 4)], I2)
    s = Screen(j, j.plan()["asks"][0])
    s.tap(j, "o1", who="Ann")
    s.tap(j, dh.NOT_SURE, who="Ann", n=61)                          # Back, on the same screen, and No
    ask = Screen(j, j.plan()["asks"][0])
    assert len(ask.shown["floor_keys"]) == 2 and ask.shown["changed"] == 'Ann said 8" on Dec 21. Ann said 8" was not right.'
    ask.tap(j, "split", who="Cy", n=62)
    assert groups(j) == [["2"], ["3"]] and {e["tapped"] for e in rows(j).values()} == {"split"}
    for x in j.screen():
        assert x["changed"].startswith('Ann said 8" on Dec 21. Ann said 8" was not right. Cy tapped "These floors are different".'), x["changed"]
        assert "was not sure" not in x["changed"]


def test_floors_taken_apart_are_told_as_taken_apart():
    j = job(TYPICAL, I3)
    s = Screen(j, j.plan()["asks"][0])
    s.tap(j, "slab:8", who="Ann")
    s.tap(j, "split", who="Ann", n=61)
    assert {x["changed"] for x in j.screen()} == {'Ann said 8" on Dec 21. Ann tapped "These floors are different".'}
    assert dh.answer_words(rows(j)["4"]) == 'Ann tapped "These floors are different" for the 4th floor.'
    # a row an earlier version stored for the same tap says so by its revisions
    for e in j.a[DOC]["floors"]:
        e.pop("tapped")
    assert {x["changed"] for x in j.screen()} == {'Ann said 8" on Dec 21. Ann tapped "These floors are different".'}


def test_a_no_to_a_figure_the_drawings_no_longer_print_is_told_beside_a_not_sure():
    ivs = [iv(2, 3)]
    j = job([read("S-203", 10, 3)], ivs)
    Screen(j, j.plan()["asks"][0]).tap(j, dh.NOT_SURE, who="Ann")
    revise(j, [unread("S-203", 3), arch("8.5"), dict(arch("9"), page_id="a2", sheet_number="A-602")], ivs)
    s = Screen(j, j.plan()["asks"][0])
    assert s.shown["changed"] == 'Ann said 10" was not right. The drawings changed since.'
    s.tap(j, not_sure_as_the_app_sends_it(s), who="Cy", n=61)
    assert j.screen()[0]["changed"] == 'Ann said 10" was not right. Cy was not sure.' and j.screen()[0]["answer"] == "not_sure"


def forget_what_was_tapped(j):
    for e in j.a[DOC]["floors"]:
        for k in ("tapped", "no_button", "rejected_with_no", "rejected_by_name"):
            e.pop(k, None)


def test_an_old_row_that_cannot_tell_a_no_from_a_not_sure_gets_words_true_for_both():
    ivs = [iv(2, 3)]
    j = job([read("S-203", 8, 3)], ivs)
    Screen(j, j.plan()["asks"][0]).tap(j, dh.NOT_SURE, who="Ann")
    forget_what_was_tapped(j)
    s, = j.screen()
    assert s["rejected"] == '8"' and s["where"] == 'S-203 prints 8".' and s["changed"] == 'Ann did not confirm 8".'
    assert "not confirmed, so it is not used" in s["why"] and "you said" not in s["why"]
    assert dh.answer_words(rows(j)["2"]) == 'Ann did not confirm 8" for the 2nd floor.'
    ask = Screen(j, j.plan()["asks"][0])                            # a Not sure on it now does not make it a No
    ask.tap(j, not_sure_as_the_app_sends_it(ask), who="Cy", n=61)
    s, = j.screen()
    assert s["where"] == 'S-203 prints 8".' and s["changed"] == 'Ann did not confirm 8". Cy was not sure.'
    revise(j, [unread("S-203", 3), arch("9")], ivs)
    assert j.screen()[0]["changed"] == 'Ann did not confirm 8". Cy was not sure. The drawings changed since.'
    # beside an earlier thickness
    j = job([read("S-203", 8, 3)], ivs)
    Screen(j, j.plan()["asks"][0]).tap(j, "o1", who="Ann")
    Screen(j, j.plan()["answered"][0][0]).tap(j, dh.NOT_SURE, who="Bo", n=61)
    forget_what_was_tapped(j)
    assert j.screen()[0]["changed"] == 'Ann said 8" on Dec 21. Bo did not confirm 8".'


def test_a_no_and_an_old_row_that_cannot_tell_are_one_question_with_each_floors_own_words():
    j = job([read("S-203", 8, 3), read("S-204", 8, 4)], I2)
    one = Screen(j, j.plan()["asks"][0])
    one.tap(j, dh.NOT_SURE, who="Ann")
    e = rows(j)["3"]
    for k in ("tapped", "no_button", "rejected_with_no", "rejected_by_name"):
        e.pop(k)
    s, = j.screen()
    assert len(s["floor_keys"]) == 2 and s["where"] == 'S-203 and S-204 print 8".'
    assert s["changed"] == 'For the 2nd floor: Ann said 8" was not right. For the 3rd floor: Ann did not confirm 8".'


@pytest.mark.parametrize("second", [115.97, None])
def test_two_earlier_answers_that_give_no_thickness_are_one_question(second):
    """their stored heights differ and the screen says of both that the answer could not be read: the same look, asked once"""
    j = one_by_one(job(TYPICAL, I3[:2]), [8, 8])
    j.a["old-0"].update(picked_inches=116.03)
    j.a["old-1"].update(**({"picked_inches": second} if second else {"floor_to_floor_in": None, "picked_inches": 111.0}))
    s, = j.screen()
    assert len(s["floor_keys"]) == 2 and s["changed"] == "Ann answered before. The earlier answer could not be read."
    assert not any(o["keep"] for o in s["options"]) and j.applied() == [None] * 2
    Screen(j, j.plan()["asks"][0]).tap(j, "slab:9")
    assert [a["height_in"] for a in j.applied()] == [115.0] * 2
    # an answer that gives no thickness is no other thickness: beside one that does, and a floor with none, it is still one question
    j = one_by_one(job(TYPICAL, I3), [8, 8, None])
    j.a["old-0"].update(picked_inches=116.03)
    s, = j.screen()
    assert s["changed"] == ("For the 4th floor: Ann answered before. The earlier answer could not be read. "
                            'For the 5th floor: Ann said 8". Please check it again.')
    j = one_by_one(job(TYPICAL, I3), [8, 8, 9])
    j.a["old-0"].update(picked_inches=116.03)
    assert groups(j) == [["4"], ["5"], ["6"]]


def test_property_what_a_person_tapped_is_what_is_told():
    """Every tap is made as the screen makes it and kept in a log. Whatever any screen says of a No, a Not sure or floors taken
    apart is in the log of every floor it is said for, and the newest of them is told until a thickness replaces it."""
    told = {"no": 0, "not_sure": 0, "split": 0}

    def drawn(R):
        out = [arch("8.5")] if R.random() < .4 else []
        for a, b in R.choice((((3, 4), (5, None)), ((3, 5),), ((3, None), (4, 5)))):
            t = R.random()
            out += (seen_only(f"S-2{a:02d}", a, 12) if t < .3 and not b else [unread(f"S-2{a:02d}", a, b)] if t < .45
                    else [read(f"S-2{a:02d}", R.choice((8, 10)), a, b)])
        return out
    ivs = [iv(2, 3), iv(3, 4), iv(4, 5)]
    for seed in range(250):
        R = random.Random(seed)
        j, log = job(drawn(R), ivs), {}
        for step in range(9):
            if R.random() < .2:
                job(drawn(R), ivs, j)
            for s in j.screen():
                for k in s["floor_keys"]:
                    acts, n = log.get(k, []), k.split("#")[0].split()[-1]
                    floor = {"2": "2nd", "3": "3rd", "4": "4th"}[n]
                    parts = re.split(r"(For [^:]+: )", s["changed"])
                    mine = parts[0] + " ".join(w for h, w in zip(parts[1::2], parts[2::2]) if floor in h or n in re.findall(r"\d+", h)
                                               or (" to " in h and int(re.findall(r"\d+", h)[0]) <= int(n) <= int(re.findall(r"\d+", h)[1])))
                    for who, fig in re.findall(r'(\w+) said ([\d.]+)" was not right', mine):
                        assert (who, "no", float(fig)) in acts, (seed, step, k, mine, acts)
                        told["no"] += 1
                    for who in re.findall(r"(\w+) was not sure", mine):
                        assert (who, "not_sure", None) in acts, (seed, step, k, mine, acts)
                        told["not_sure"] += 1
                    for who in re.findall(r'(\w+) tapped "These floors are different"', mine):
                        assert (who, "split", None) in acts, (seed, step, k, mine, acts)
                        told["split"] += 1
                    if s["rejected"]:
                        assert any(a[1] == "no" and f'{a[2]:g}"' == s["rejected"] for a in acts), (seed, step, k, s["where"], acts)
                    last = acts[-1] if acts else None
                    if last and last[1] == "no":
                        assert f'{last[0]} said {last[2]:g}" was not right' in mine or s["rejected"] == f'{last[2]:g}"', (seed, step, k, mine, acts)
                    if last and last[1] == "not_sure":
                        assert f"{last[0]} was not sure" in mine, (seed, step, k, mine, acts)
            open_ = j.plan()["asks"] + [q for q, _r in j.plan()["answered"]]
            s, who = Screen(j, R.choice(open_)), R.choice(("Ann", "Bo", "Cy"))
            for again in range(R.choice((1, 1, 2))):                 # 2: Back, on the same screen
                acts = ["pick", "other", "not_sure", "not_sure"] + (["no", "no"] if "no" in s.shown["buttons"] else []) + (["split"] if s.shown["split"] else [])
                act = R.choice(acts)
                if act == "pick" and not s.shown["options"]:
                    act = "other"
                choice = {"pick": lambda: R.choice(s.shown["options"])["id"], "other": lambda: "slab:9", "no": lambda: dh.NOT_SURE,
                          "split": lambda: "split", "not_sure": lambda: not_sure_as_the_app_sends_it(s)}[act]()
                try:
                    s.tap(j, choice, who=who, n=60 + 2 * step + again)
                except dh.Refused:
                    break                                            # taken apart in between
                fig = float(next(o["label"] for o in s.shown["options"] if o["proposed"]).split("Yes, ")[1].split('"')[0]) if act == "no" else None
                for k in s.shown["floor_keys"]:
                    log.setdefault(k, []).append((who, "pick" if act in ("pick", "other") else act, fig))
                s.shown["answer"] = "yes" if act in ("pick", "other") else "not_sure"
                if act in ("no", "split"):
                    break                                            # the app reads the list again
    assert all(n > 100 for n in told.values()), told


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


def test_the_picture_route_opens_a_question_other_floors_joined_and_the_answer_route_takes_it():
    R, h, keys, mine, post = _app()
    crop = lambda q: R.AQuestionTheScreenListsAsAnsweredCanBeOpenedAndChanged()._crop(h, q["id"]).status_code
    docs = h.db[dh.COLLECTION].docs
    docs[:] = [dict(docs[0], answer=dh.NOT_SURE, picked_inches=None, rejected_slab_in=8.0)]      # a No, on the first of the two floors
    before = mine()
    first = next(q for q in before if q["floor_keys"] == [keys[0]])
    other = next(q for q in before if keys[1] in q["floor_keys"])
    assert first["rejected"] == '8"' and crop(first) == 200
    assert post(R, h, "pm_full", other, "not_sure").status_code == 200
    assert [q["floor_keys"] for q in mine()] == [keys]                                     # the two are one question now
    assert crop(first) == 200
    r = post(R, h, "admin", first, "slab:9")
    assert r.status_code == 200 and set(r.json()["floor_revs"]) == {keys[0]}, r.text
    assert R.run(h.send("admin", "GET", "deck-height-questions/none/crop")).status_code == 404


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


# ── one thickness, one tap: also after a revision, on a phone, and when an answer is corrected ─────────────────────────

NINE = [iv(n - 1, n) for n in range(2, 11)]


def own_plans(first, inches, k=9):
    """each floor's own framing plan: S-2xx, S-3xx ... for the 2nd floor up"""
    return [read(f"S-{first + n}", inches, n) for n in range(2, 2 + k)]


def test_nine_plans_revised_to_one_new_thickness_are_one_question():
    j = job(own_plans(200, 8), NINE)
    Screen(j, j.plan()["asks"][0]).tap(j, "o1", who="Ann")
    revise(j, own_plans(200, 10), NINE)
    s, = j.screen()
    assert s["question"] == 'Floors 1 to 9: 9 sheets now print a 10" slab. Use 10"?' and len(s["floor_keys"]) == 9, s["question"]
    assert s["where"].startswith('They printed 8" when Ann answered on Dec 21.'), s["where"]
    assert [p["sheet"] for p in s["pictures"]] == ["S-202", "S-203", "S-204"] and s["split"]
    assert "S-205" in s["help"] and "not pictured" in s["help"], s["help"]
    assert "Each sheet is for its own floors." in s["help"] and "These floors are different" in s["help"]
    Screen(j, j.plan()["asks"][0]).tap(j, "o1", who="Ann", n=61)
    assert [a["picked_slab_in"] for a in j.applied()] == [10.0] * 9 and not j.plan()["asks"]


def test_floors_answered_one_by_one_against_the_same_new_thickness_are_one_question():
    j = one_by_one(job(own_plans(200, 10), NINE), [8] * 9)
    s, = j.screen()
    assert s["conflict"] and s["question"] == 'Floors 1 to 9: 9 sheets print a 10" slab. Use 10"?'
    Screen(j, j.plan()["asks"][0]).tap(j, next(o["id"] for o in s["options"] if o["keep"]))
    assert [a["picked_slab_in"] for a in j.applied()] == [8.0] * 9 and not j.plan()["asks"]


def test_now_and_it_printed_are_said_only_of_a_sheet_that_was_there():
    j = job(own_plans(200, 8, 2), NINE[:2])
    Screen(j, j.plan()["asks"][0]).tap(j, "o1", who="Ann")
    revise(j, own_plans(300, 10, 2), NINE[:2])
    s, = j.screen()
    assert " now " not in s["question"] and "They printed" not in s["where"] and "It printed" not in s["where"], (s["question"], s["where"])
    assert s["where"].startswith('The earlier plan'), s["where"]


@pytest.mark.parametrize("n", (9, 29))
def test_renumbered_sheets_are_said_once_for_all_the_floors(n):
    word = lambda x: ORD.get(x, f"{x}TH")
    sheets = lambda first: [rec(f"S-{first + x}", f"{word(x)} FLOOR FRAMING PLAN", 'SLAB THICKNESS AT FLOOR, U.O.N.: 8"', f"S-{first + x}")
                            for x in range(4, 4 + n)]
    ivs = [iv(x, x + 1) for x in range(3, 3 + n)]
    j = job(sheets(200), ivs)
    Screen(j, j.plan()["asks"][0]).tap(j, "o1", who="Ann")
    revise(j, sheets(300), ivs)
    s, = j.screen()
    assert s["changed"] == (f'Ann said 8". {n} sheets are no longer used for these floors. '
                            f'{n} sheets were added for these floors and print 8".'), s["changed"]
    assert "8\"; the slab sheet" not in s["where"]                       # not a second time before the walls
    assert [o["label"] for o in s["options"]] == ['Yes, 8" slab']        # and no second button for the same thickness


def test_a_sheet_that_is_new_to_a_floor_did_not_change():
    j = job(own_plans(200, 8, 2), NINE[:2])
    Screen(j, j.plan()["asks"][0]).tap(j, "o1", who="Ann")
    revise(j, own_plans(200, 8, 2) + [unread("S-210", 2, 3)], NINE[:2])
    s, = j.screen()
    assert s["changed"] == 'Ann said 8". S-210 was added for these floors.', s["changed"]


def test_what_changed_for_some_of_the_floors_is_said_for_them():
    j = job(own_plans(200, 8, 4), [iv(n - 1, n) for n in range(2, 6)])
    Screen(j, j.plan()["asks"][0]).tap(j, "o1", who="Ann")
    revise(j, own_plans(300, 8, 2) + own_plans(200, 8, 4)[2:], [iv(1, 2), iv(2, 3), iv(3, 4), iv(4, 5, 130)])
    s = max(j.screen(), key=lambda s: len(s["floor_keys"]))
    assert s["changed"].count("S-302 and S-303 were added for these floors and print 8\".") == 1, s["changed"]
    assert "For floors 1 and 2: " in s["changed"] or len(s["floor_keys"]) == 2, s["changed"]


def test_after_a_no_a_long_list_of_sheets_is_a_count():
    j = job([r for n in (200, 230) for r in own_plans(n, 8)] + [arch("8")], NINE)
    Screen(j, j.plan()["asks"][0]).tap(j, dh.NOT_SURE, who="Ann")
    s, = j.screen()
    assert s["slab_ask"] and '18 sheets print 8".' in s["where"] and "S-20" not in s["where"], s["where"]


TYPICAL_8 = rec("S-210", "TYPICAL FLOOR FRAMING PLAN", 'SLAB THICKNESS AT FLOOR, U.O.N.: 8"', "S-210")


def test_a_typical_plan_that_was_read_is_not_called_unread():
    ivs = [iv(n - 1, n) for n in range(2, 6)]
    j = job([TYPICAL_8, read("S-202", 8, 2)], ivs)
    for s in j.screen():
        assert "could not be read" not in repr(s) and "S-210 prints a slab note" not in repr(s), s
        assert s["pictures"][0]["label"] == '8" slab', s["pictures"]


@pytest.mark.parametrize("was,sheet,title", (
    ([TYPICAL_8], "S-215", "TYPICAL FLOOR FRAMING PLAN"),
    ([rec("A-102", "2ND FLOOR PLAN", "SEE NOTES", "A-102", disc="AR"),
      rec("A-103", "TYPICAL FLOOR PLAN", 'SLAB THICKNESS AT FLOOR, U.O.N.: 9"', "A-103", disc="AR")], "S-210", "TYPICAL FLOOR PLAN")))
def test_an_unread_typical_plan_is_shown_though_a_plan_of_the_same_title_was_read(was, sheet, title):
    """the structural plan decides: one the app cannot read is never passed over because another sheet has its title"""
    ivs, late = [iv(n - 1, n) for n in range(2, 6)], rec(sheet, title, "SEE GENERAL NOTES", sheet)
    was = was + [read("S-202", 8, 2)]
    j = job(was, ivs)
    for q in list(j.plan()["asks"]):
        Screen(j, q).tap(j, "o1", who="Ann")
    assert all(j.applied())
    revise(j, was + [late], ivs)
    assert not any(j.applied()[1:]) and any(sheet in s["changed"] for s in j.screen())
    for s in job(was + [late], ivs).screen():
        assert s["floor_keys"] == [dh.floor_key(j.qs[0])] or sheet in [p["sheet"] for p in s["pictures"]], s["pictures"]


def test_taking_out_one_floors_plan_keeps_the_other_floors_answers():
    ivs = [iv(n - 1, n) for n in range(2, 6)]
    j = job([TYPICAL_8] + own_plans(200, 8, 4), ivs)
    Screen(j, j.plan()["asks"][0]).tap(j, "o1", who="Ann")
    revise(j, [TYPICAL_8] + [r for r in own_plans(200, 8, 4) if r["sheet_number"] != "S-204"], ivs)
    assert [a is not None for a in j.applied()] == [True, True, False, True]
    s, = j.screen()
    assert s["question"].startswith("The 3rd floor: ") and s["changed"] == 'Ann said 8". S-204 is no longer used for this floor.', s["changed"]


def test_an_answer_saved_while_a_read_typical_plan_was_called_unread_still_counts():
    """the version before this one hashed that plan as an unread one: the drawings are the same, so nobody is asked again"""
    ivs, recs = [iv(n - 1, n) for n in range(2, 6)], [TYPICAL_8, read("S-202", 8, 2)]
    j = job(recs, ivs)
    for q in list(j.plan()["asks"]):
        Screen(j, q).tap(j, "o1", who="Ann")
    # what that version stored for these very drawings (computed by it)
    stored = {"FLOOR_1": "e612b07d84258cd874b17681", **{f"FLOOR_{n}": "5da9b9b17db47d2753cf3c05" for n in (2, 3, 4)}}
    for q, e in zip(j.qs, j.a[DOC]["floors"]):
        assert e["key"] == dh.floor_key(q) and stored[q["level_token"]] != q["evidence"]["hash"]
        e["evidence"] = dict(e["evidence"], unread=["S-210"], hash=stored[q["level_token"]])
    assert all(j.applied()) and not j.plan()["asks"]
    # a Not sure of that version is on these drawings too: nothing "changed since"
    e = j.a[DOC]["floors"][3]
    e.update(unsure=True, unsure_by="Bo", unsure_by_name="Bo", unsure_at=T0, unsure_evidence=stored["FLOOR_4"], tapped="not_sure", rejected_slab_in=None)
    s, = j.screen()
    assert "Bo was not sure" in s["changed"] and "The drawings changed" not in s["changed"], s["changed"]
    # a screen of that version still open on these drawings: its tap is taken, not refused as "the drawings changed"
    fresh = job(recs, ivs)
    q = next(q for q in fresh.plan()["asks"] if len(q.get("floor_keys") or []) == 3)
    held = Screen(fresh, q)
    held.shown["evidence"] = dh.question_evidence({"evidence_by": {k: {"hash": stored["FLOOR_2"]} for k in q["floor_keys"]}}) + ":no"
    held.tap(fresh, "o1", who="Ann")
    assert [x is not None for x in fresh.applied()] == [False, True, True, True]
    # and a real change is still a change
    revise(j, [rec("S-210", "TYPICAL FLOOR FRAMING PLAN", 'SLAB THICKNESS AT FLOOR, U.O.N.: 10"', "S-210"), read("S-202", 8, 2)], ivs)
    assert [x is not None for x in j.applied()][1:] == [False] * 3


def test_a_no_or_a_split_puts_no_tick_on_not_sure():
    j = job(own_plans(200, 8, 2), NINE[:2])
    s = Screen(j, j.plan()["asks"][0])
    s.tap(j, dh.NOT_SURE, who="Ann")                        # the No button of a one-figure question
    after, = j.screen()
    assert after["answer"] is None and after["tapped"] is None and 'Ann said 8" was not right' in after["where"] + after["changed"]
    Screen(j, j.plan()["asks"][0]).tap(j, dh.NOT_SURE if "no" not in after["buttons"] else dh.UNSURE, who="Ann", n=61)
    after, = j.screen()
    assert after["answer"] == "not_sure" and after["tapped"] == "not_sure"
    j = job(own_plans(200, 8, 2), NINE[:2])
    Screen(j, j.plan()["asks"][0]).tap(j, "split", who="Ann")
    assert [(s["answer"], s["tapped"]) for s in j.screen()] == [(None, None)] * 2


def test_one_saved_floor_is_corrected_and_the_others_stay_saved():
    """floors saved with one tap are listed one by one: correcting the 4th withdraws nobody else's answer"""
    j = job(own_plans(200, 8, 6), NINE[:6])
    Screen(j, j.plan()["asks"][0]).tap(j, "o1", who="Ann")
    shown = [Screen(j, q) for q in dh.shown_questions(j.plan())]
    assert [s.shown["answer"] for s in shown] == ["yes"] * 6 and not any(s.shown["split"] for s in shown)
    four = next(s for s in shown if s.shown["floor_keys"] == [dh.floor_key(j.qs[3])])
    four.tap(j, "slab:10", who="Ann", n=61)
    assert [a["picked_slab_in"] for a in j.applied()] == [8.0, 8.0, 8.0, 10.0, 8.0, 8.0] and not j.plan()["asks"]


def test_what_is_saved_is_listed_first_the_newest_last():
    recs, ivs = own_plans(200, 8, 3) + [read(f"S-20{n}", 10, n) for n in range(5, 8)] + [arch("8")], [iv(n - 1, n) for n in range(2, 8)]
    j = job(recs, ivs)
    listed = lambda: [dh.person_question(q, j.a) for q in dh.shown_questions(j.plan())]
    assert len(listed()) == 2
    Screen(j, j.plan()["asks"][1]).tap(j, "o1", who="Ann")
    assert [x["answer"] for x in listed()] == ["yes"] * 3 + [None]
    Screen(j, j.plan()["asks"][0]).tap(j, "o1", who="Ann", n=61)
    assert [x["floor_keys"][0] for x in listed()] == [dh.floor_key(q) for q in j.qs[3:] + j.qs[:3]]
    assert listed()[-1]["question"] == 'The 3rd floor: 8" slab, read from S-204. Correct?'      # not the architect's sheet too


def test_the_thickness_that_is_saved_is_not_called_an_earlier_answer():
    j = job(own_plans(200, 8, 1), NINE[:1])
    Screen(j, j.plan()["asks"][0]).tap(j, "slab:9", who="Ann")
    s = Screen(j, dh.shown_questions(j.plan())[0]).shown
    nine = next(o for o in s["options"] if o["label"].endswith('9" slab'))
    assert s["where"].startswith('Saved: 9" slab') and nine["detail"].startswith("Walls would be "), nine


def test_the_list_of_disagreements_names_every_floors_sheet():
    from lib import plan_disagree as pd
    recs, ivs = own_plans(200, 8, 6), NINE[:6]
    lv = {"sheet": "A-301", "title": "S", "levels": [], "intervals": ivs, "proof": True}
    facts = dh.slab_facts_ex(recs, storeys=[i["to_token"] for i in ivs])[0]
    want = [f"S-20{n}" for n in range(2, 8)]
    j = job(recs, ivs)
    Screen(j, j.plan()["asks"][0]).tap(j, "slab:9", who="Ann")
    line, = pd.slab_findings(lv, facts, j.qs, j.a)
    assert "S-202 to S-207" in line["sentence"] and [p["sheet"] for p in line["places"]] == want, (line["sentence"], line["places"])
    j = one_by_one(job(recs, ivs), [9] * 6)                              # an earlier answer kept against the plans
    s, = j.screen()
    Screen(j, j.plan()["asks"][0]).tap(j, next(o["id"] for o in s["options"] if o["keep"]))
    line, = pd.slab_findings(lv, facts, j.qs, j.a)
    assert "S-202 to S-207" in line["sentence"] and [p["sheet"] for p in line["places"]] == want, (line["sentence"], line["places"])


def test_property_a_change_is_said_once_and_only_of_the_sheets_it_is_true_of():
    """Random plans, answered, then renumbered, revised, merged into one typical plan or taken out. The oracle is the two sets of
    drawings: what the text says of a named sheet is so, nothing is said twice, and it stays short however many floors there are."""
    told = 0
    for seed in range(250):
        R = random.Random(seed)
        k = R.randint(2, 9)
        ivs = NINE[:k]

        def draw(first):
            out = {}
            for n in range(2, 2 + k):
                out[f"S-{first + n}"] = (n, R.choice((8, 8, 8, 10)))
            return out
        a = draw(200)
        b = {}
        for s, (n, v) in a.items():
            how = R.choice(("same", "same", "renumbered", "revised"))
            b[s if how != "renumbered" else s.replace("S-2", "S-3")] = (n, v if how != "revised" else 18 - v)
        recs = lambda d: [read(s, v, n) for s, (n, v) in d.items()]
        j = job(recs(a), ivs)
        for q in list(j.plan()["asks"]):
            Screen(j, q).tap(j, "o1", who="Ann")
        revise(j, recs(b), ivs)
        for s in j.screen():
            text = s["changed"] or s["read_note"].split("Structural plan")[0]
            floors = {q["floor"]: q for q in j.qs if dh.floor_key(q) in s["floor_keys"]}
            assert floors
            said = [x.split(": ", 1)[-1] for x in re.split(r"(?<=\.) ", text) if x]
            assert len(said) == len(set(said)) and len(text) < 420, (seed, text)
            for x in said:
                m = re.match(r"(S-\d+) now prints (\d+)", x)
                if m:
                    assert m[1] in a and a[m[1]][1] != b[m[1]][1] == int(m[2]), (seed, x)
                m = re.match(r"(S-\d+) was added for .* and prints (\d+)", x)
                if m:
                    assert m[1] not in a and b[m[1]][1] == int(m[2]), (seed, x)
                m = re.match(r"(S-\d+) is no longer used", x)
                if m:
                    assert m[1] in a and m[1] not in b, (seed, x)
                told += bool(re.match(r"S-|\d+ sheets", x))
    assert told > 300, told
