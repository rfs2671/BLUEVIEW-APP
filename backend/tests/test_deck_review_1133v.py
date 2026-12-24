"""PR #1133, delta review 2026-12-22: after "These floors are different" no old screen answers the floors together, and an
answer is taken only for floors that are a question right now. A floor with no question shows the slab notes word for word."""
from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone

from lib import plan_deck_height as dh
from tests.test_deck_review_1133g import TYPES, Job, iv, rec
from tests.test_deck_review_1133t import IVS, TWO, head, job, read

T0 = datetime(2026, 12, 22, 10, tzinfo=timezone.utc)
TYPICAL = [head("S-203", "3RD-5TH FLOOR FRAMING PLAN")]
I3 = [iv(2, 3), iv(3, 4), iv(4, 5)]


class Screen:
    """what one person has on screen, and the tap that posts it back"""
    def __init__(self, j, q):
        self.q, self.shown = q, dh.person_question(q, j.a)

    def tap(self, j, choice, who, n):
        """as the route: the document as it is now; save only over the revision it was made from"""
        stored = j.a.get(dh.floors_doc_id("p"))
        doc, changed = dh.write_answer("p", "c", stored, j.qs, j.a, choice, question_id=self.q["id"],
                                       evidence=self.shown["evidence"], floor_revs=self.shown["floor_revs"], user_id=who, name=who,
                                       role="admin", now=T0 + timedelta(minutes=n))
        return doc, changed, (stored or {}).get("rev")


def refused(j, screen, choice, who="Bo", n=99):
    try:
        screen.tap(j, choice, who, n)
    except dh.Refused as e:
        return e.code
    return ""


def split_by(j, q, who="Ann", n=1):
    doc, _c, _r = Screen(j, q).tap(j, "split", who, n)
    j.a[doc["_id"]] = doc


def test_an_old_group_screen_answers_nothing_after_a_split():
    j = job(TYPICAL, I3)
    old = Screen(j, j.plan()["asks"][0])
    split_by(j, j.plan()["asks"][0])
    assert [list(s["floor_revs"].values()) for s in j.screen()] == [[1], [1], [1]], [s["floor_revs"] for s in j.screen()]
    assert refused(j, old, "slab:10") == "refresh"
    assert [a for a in j.applied() if a] == []
    # one floor's old revisions are stale too
    assert refused(j, old, "not_sure") == "refresh"


def test_an_answer_is_taken_only_for_floors_that_are_a_question_now():
    j = job(TYPICAL, I3)
    g = j.plan()["asks"][0]
    two = dh.group_question("p", [j.qs[0], j.qs[1]])                    # never listed: two of the three
    assert refused(j, Screen(j, two), "slab:10") == "refresh"
    one = Screen(j, j.qs[0])                                            # one floor out of a listed group
    assert refused(j, one, "slab:10") == "refresh"
    assert refused(j, Screen(j, g), "slab:10") == ""


def test_going_back_to_a_group_you_answered_still_works():
    j = job(TYPICAL, I3)
    q = j.plan()["asks"][0]
    j.answer(q, "slab:10")
    j.answer(q, "slab:8")
    assert [a["height_in"] for a in j.applied()] == [116.0] * 3


def test_property_two_people_stale_screens_and_splits():
    """Whatever two people tap, from whatever screen, however old, or both at once: an answer that is taken covered exactly
    the floors of a question that existed at the moment it was saved, and no split floors are ever answered together."""
    taken = saw_split = 0
    for seed in range(400):
        R = random.Random(seed)
        recs, ivs = R.choice(((TYPICAL, I3), (TWO, IVS), ([read("S-210", "3RD-5TH FLOOR FRAMING PLAN", 8)], I3)))
        j = job(recs, ivs)
        screens, taken_apart = {"Ann": [], "Bo": []}, set()
        for step in range(14):
            who = R.choice(("Ann", "Bo"))
            if not screens[who] or R.random() < .4:
                pool = j.plan()["asks"] + [q for q, _r in j.plan()["answered"]]
                if pool:
                    screens[who].append(Screen(j, R.choice(pool)))
                continue
            both = [R.choice(screens[who])]
            if R.random() < .25 and screens["Bo" if who == "Ann" else "Ann"]:          # the same moment
                both.append(R.choice(screens["Bo" if who == "Ann" else "Ann"]))
            made = []
            for i, s in enumerate(both):                                                 # both read the same document
                choice = R.choice(("split", "slab:8", "slab:10", "slab:12", "unsure"))
                if choice == "split" and len(s.shown["floor_revs"]) < 2:
                    choice = "slab:9"
                name = who if i == 0 else ("Bo" if who == "Ann" else "Ann")
                try:
                    made.append((s, choice, name, s.tap(j, choice, name, step)))
                except dh.Refused:
                    continue
            for i, (s, choice, name, (doc, changed, over)) in enumerate(made):
                if not changed:
                    continue
                if (j.a.get(dh.floors_doc_id("p")) or {}).get("rev") != over:            # lost the race: read again
                    try:
                        doc, changed, over = s.tap(j, choice, name, step)
                    except dh.Refused:
                        continue
                    if not changed:
                        continue
                keys = frozenset(s.shown["floor_revs"])
                mine = (j.a.get(dh.floors_doc_id("p")) or {}).get("floors") or []
                back = all(next((e.get("sent_floors") for e in mine if e["key"] == k), None) == sorted(keys) for k in keys)
                sets = {frozenset(a.get("floor_keys") or [dh.floor_key(a)]) for a in j.plan()["asks"]}
                sets |= {frozenset([dh.floor_key(q)]) for q, _r in j.plan()["answered"]}
                assert keys in sets or back, (seed, step, choice, sorted(keys), [sorted(x) for x in sets])
                if choice != "split":
                    assert len(keys) == 1 or not keys & taken_apart, (seed, step, choice, sorted(keys), sorted(taken_apart))
                    taken += 1
                else:
                    taken_apart |= keys
                    saw_split += 1
                j.a[doc["_id"]] = doc
            for q in j.plan()["asks"]:
                ks = set(q.get("floor_keys") or [dh.floor_key(q)])
                assert len(ks) == 1 or not ks & taken_apart, (seed, step, sorted(ks))
    assert taken > 500 and saw_split > 50, (taken, saw_split)


# ── a floor with no question shows what the drawings say about slabs ───────────

NOTES = [("S-001", "GENERAL NOTES", 'ALL SLABS 10" THK. U.O.N.'), ("S-002", "GENERAL NOTES", "SLAB: SEE SCHEDULE"),
         ("S-203", "3RD FLOOR FRAMING PLAN", '10" FLAT PLATE'), ("S-100", "FOUNDATION PLAN", 'SLAB ON GRADE 6"')]


def built_with(notes, pages=None, ivs=None):
    recs = [rec(s, t, words, s) for s, t, words in notes]
    pages = pages if pages is not None else [{"sheet_number": s, "sheet_title": t, "_id": s, "discipline": "ST"} for s, t, _w in notes]
    j = Job()
    facts, un = dh.slab_facts_ex(recs, storeys=["FLOOR_3"])
    lv = {"sheet": "A-301", "title": "S", "levels": [], "intervals": ivs or [iv(2, 3)], "proof": True}
    j.built = dh.build_questions("p", lv, facts, TYPES, unread=dh.unread_structural_safe(pages, facts, recs, unscoped=un),
                                 texts=dh.slab_texts(recs), mentions=dh.slab_mentions(recs))
    j.qs = j.built["questions"]
    return j


def test_the_slab_notes_that_could_apply_are_shown_word_for_word():
    j = built_with(NOTES[1:], ivs=[iv(1, 2), iv(2, 3)])
    rows = [r for r in dh.no_slab_floors(j.built, {}, TYPES, None) if r["level_token"] == "FLOOR_2"]
    assert rows, j.screen()
    said = [(n["sheet"], n["quote"]) for n in rows[0]["notes"]]
    assert ("S-002", "SLAB: SEE SCHEDULE") in said and ("S-203", '10" FLAT PLATE') in said, said
    assert "S-100" not in [s for s, _q in said]                                   # a foundation note is not this floor's
    assert "read a slab thickness on S-203" in rows[0]["why"], rows[0]["why"]
    q = rows[0]["question"]
    assert dh.person_question(q, {})["other"]["prefill"] is None and not q["options"]


def test_a_plan_with_no_slab_words_says_so_and_shows_its_sheet():
    j = built_with([], pages=[{"sheet_number": "S-203", "sheet_title": "3RD FLOOR FRAMING PLAN", "_id": "p3", "discipline": "ST"}])
    row = dh.no_slab_floors(j.built, {}, TYPES, None)[0]
    assert row["why"] == "S-203 is the plan for this floor, but the app found no slab note on it." and row["notes"] == []
    assert [(p["part"], p["sheet"]) for p in dh.person_question(row["question"], {})["pictures"]] == [("unread", "S-203")]
