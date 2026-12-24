"""Independent review of 2f72631c (2026-12-22): three invariants.

A  an answer is valid only for the evidence the person was shown
B  every slab note is either read or shown
C  no answer is lost
"""
from __future__ import annotations

import asyncio
import copy
import random
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from unittest.mock import patch

from lib import plan_deck_height as dh

T0 = datetime(2026, 12, 22, 10, tzinfo=timezone.utc)


def rec(sheet, title, text, page, tier="text_layer", disc="ST", rt="note", **kw):
    return dict({"quote": text, "sheet_number": sheet, "sheet_title": title, "page_id": page, "page_number": 1,
                 "record_type": rt, "tier": tier, "source": tier, "discipline": disc, "file_id": "f1", "file_hash": "h1"}, **kw)


def iv(a, b, inches=124):
    ft, i = divmod(inches, 12)
    return {"from": f"FLOOR {a}", "to": f"FLOOR {b}", "from_token": f"FLOOR_{a}", "to_token": f"FLOOR_{b}",
            "inches": Fraction(inches), "text": f"{ft}'-{i}\""}


TYPES = [{"sheet": "A-601", "title": "PARTITION TYPES", "tags": ["P1A"], "layers_per_side": 1, "each_side": True,
          "layers_side1": 1, "layers_side2": 1, "quote": "SLAB TO UNDERSIDE OF DECK", "page_id": "pw", "page_number": 1}]
ORD = {2: "2ND", 3: "3RD", 4: "4TH"}


def note(sheet, floor, t, page=None, **kw):
    return rec(sheet, f"{ORD[floor]} FLOOR FRAMING PLAN", f'SLAB THICKNESS AT FLOOR, U.O.N.: {t}"', page or sheet, **kw)


def arch(t):
    return rec("A-601", "ASSEMBLIES", f'FLOOR TYPE: TYPICAL FLOOR | DESCRIPTION: {t}" IN-CAST MONOLITHIC SLAB', "a", disc="AR", rt="schedule")


def typical(t):
    return rec("S-204", "TYPICAL FLOOR FRAMING PLAN", f'SLAB THICKNESS AT FLOOR, U.O.N.: {t}"', "p4")


class Job:
    def __init__(self):
        self.a, self.n, self.qs, self.built = {}, 0, [], None

    def build(self, recs, ivs=None, pages=None):
        ivs = ivs or [iv(1, 2)]
        facts, un = dh.slab_facts_ex(recs, storeys=[i["to_token"] for i in ivs])
        lv = {"sheet": "A-301", "title": "S", "levels": [], "intervals": ivs, "proof": True}
        self.built = dh.build_questions("p", lv, facts, TYPES, unread=dh.unread_structural_safe(pages or [], facts, recs, unscoped=un),
                                        texts=dh.slab_texts(recs))
        self.qs = self.built["questions"]
        return self

    def answer(self, q, choice, name="Ann"):
        """what the app and the route do: show the question, post back what it showed"""
        self.n += 1
        shown = dh.person_question(q, self.a)
        doc, _changed = dh.write_answer("p", "c", self.a.get(dh.floors_doc_id("p")), self.qs, self.a, choice, question_id=q["id"],
                                        evidence=shown["evidence"], floor_revs=shown["floor_revs"], user_id=name, name=name,
                                        role="admin", now=T0 + timedelta(minutes=self.n))
        self.a[doc["_id"]] = doc
        return next(e for e in doc["floors"] if e["key"] in shown["floor_revs"])

    def plan(self):
        return dh.plan_asks("p", self.qs, self.a)

    def states(self):
        return [dh.resolve(q, self.a)["state"] for q in self.qs]

    def applied(self):
        return [dh.applied(q, self.a) for q in self.qs]

    def screen(self):
        return [dh.person_question(q, self.a) for q in self.plan()["asks"]]


# ══ INVARIANT A: an answer is valid only for the evidence the person was shown ════════════════════════════════════

def _yes(recs, ivs=None):
    j = Job().build(recs, ivs)
    j.answer(j.plan()["asks"][0], "o1")
    assert j.states() == ["confirmed"]
    return j


def test_a1_a_second_sheet_printing_10_is_asked_again_and_says_so():
    j = _yes([note("S-202", 2, 8)])
    j.build([note("S-202", 2, 8), note("S-212", 2, 10)])
    assert j.applied() == [None]
    pq = j.screen()[0]
    assert pq["answer"] is None and 'Ann said 8".' in pq["changed"] and 'S-212 was added for this floor and prints 10".' in pq["changed"], pq["changed"]


def test_a2_the_floor_to_floor_and_the_slab_growing_together_is_not_the_same_answer():
    j = _yes([note("S-202", 2, 8)])
    j.build([note("S-202", 2, 10)], [iv(1, 2, 126)])
    assert j.applied() == [None]
    pq = j.screen()[0]                                   # ruled 2026-12-22: a kept answer the plan now contradicts is the conflict screen
    assert pq["conflict"] and pq["question"] == 'The 1st floor: S-202 now prints a 10" slab. Use 10"?', pq["question"]
    assert 'S-202 now prints 10" (it printed 8").' in pq["read_note"] and "floor to floor is now 10'-6\"" in pq["read_note"]
    assert pq["where"].endswith("(with 8\", 9'-10\").") and [o["label"] for o in pq["options"]][-1] == 'No, keep 8"', pq["where"]


def test_a3_a_note_that_became_unreadable_and_a_revised_typical_plan_are_asked_again():
    j = _yes([note("S-202", 2, 8), arch(8)])
    j.build([rec("S-202", "2ND FLOOR FRAMING PLAN", 'SLAB THICKNESS: 10" AT EAST BAY', "S-202"), arch(8)])
    assert j.applied() == [None] and "S-202" in j.screen()[0]["changed"]
    j = Job().build([typical(8), arch(8)])
    j.answer(j.plan()["asks"][0], "o1")
    assert j.applied()[0] is not None
    j.build([typical(10), arch(8)])
    assert j.applied() == [None] and '10"' in j.screen()[0]["changed"]


def test_a4_a_plain_reindex_with_new_ids_asks_nothing():
    recs = [note("S-202", 2, 8), rec("S-202", "2ND FLOOR FRAMING PLAN", '8" SLAB TYP. SEE SECTION', "S-202"), arch("8.5")]
    j = _yes(recs)
    again = [dict(r, page_id="new-" + r["page_id"], file_id="f2", file_hash="h2", page_number=9, id="x%d" % i)
             for i, r in enumerate(reversed(recs))]
    j.build(again)
    assert j.states() == ["confirmed"] and j.screen() == []


def test_a5_an_answer_stored_before_this_change_is_asked_once_more_prefilled_and_kept():
    j = Job().build([note("S-202", 2, 8)])
    old = dh.make_answer("p", "c", j.plan()["asks"][0], "o1", user_id="u", name="Ann", role="admin", now=T0)
    old.pop("evidence"), old.pop("picked_slab_in")
    old.update(picked_inches=116.0, floor_to_floor_in=124.0)                  # as such a row really was stored: a height
    j.a = {old["_id"]: dict(old)}
    assert j.applied() == [None]
    pq = j.screen()[0]
    assert pq["answer"] is None and pq["changed"] == 'Ann said 8". Please check it again.'
    assert pq["earlier_option"] == "o1"
    j.answer(j.plan()["asks"][0], "o1")
    assert j.applied()[0]["height_in"] == 116.0 and j.screen() == []
    assert j.a[old["_id"]] == old and len(j.a) == 2          # the old row is read, never written or deleted


# ══ INVARIANT B: every slab note is either read or shown ══════════════════════════════════════════════════════════
S3 = ("S-203", "3RD FLOOR FRAMING PLAN", "p3")


def _one(text, with_8=True):
    recs = ([rec(*S3[:2], 'SLAB THICKNESS AT FLOOR, U.O.N.: 8"', "p3")] if with_8 else []) + [rec(*S3[:2], text, "p3")]
    return Job().build(recs, [iv(2, 3)], pages=[{"sheet_number": "S-203", "sheet_title": S3[1], "_id": "p3", "discipline": "ST"}])


def _asked_or_listed(j, text):
    q = j.qs[0]
    return (q["state"] != "settled") or any(u["quote"] == text for u in q["other_notes"])


SWALLOWED = ['METAL DECK W/ 5" CONCRETE FILL', 'PROVIDE 10-INCH CONCRETE SLAB U.O.N.', "SLAB DEPTH: 0'-10\" U.O.N.",
             'NOTE 10" THICK SLAB AT CORRIDOR', 'NOTES 10" THK. SLAB AT CORRIDOR', 'SLAB TYPE 10" TYP.', 'COMPOSITE METAL DECK W/ 8" CONCRETE TOPPING',
             'CONCRETE SLAB W/ 10" DROP PANELS', '8-INCH CONCRETE SLAB', '10" SLAB W/ 12" HAUNCH', '8IN SLAB', '200MM SLAB', 'SLAB 10″ TYP.',
             'SLAB DEPTH = 10', 'STRUCTURAL SLAB 0\'-10" U.O.N.', 'CONC. SLAB: 1\'-0"']


def test_b1_nothing_is_swallowed_each_is_asked():
    for t in SWALLOWED:
        j = _one(t)
        assert j.qs[0]["state"] == "ask", (t, j.qs[0]["state"], j.qs[0]["other_notes"])


def test_b2_a_note_with_a_number_that_is_not_asked_is_listed_with_its_count():
    for t in ["SLAB SHALL BE TEN INCHES (10) DEEP", "PROVIDE (2) PRECAST PLANK BEARING PADS", "COMPACTED FILL IN 6 LIFTS", "SLAB ZONE 7"]:
        j = _one(t)
        assert [u["quote"] for u in j.qs[0]["other_notes"]] == [t], (t, j.qs[0]["other_notes"])
        pq = j.screen()[0]
        # listed to a person either way: counted when it could state a thickness, else in the list of those that could not
        assert [n["quote"] for n in pq["notes"] + pq["also_notes"]] == [t] and (pq["notes_line"] or pq["also_line"])


def test_b3_anchored_non_figures_are_not_counted_and_can_still_be_opened():
    for t in ["SLAB REINFORCEMENT #5@12\" O.C.", "SLAB CONCRETE 6000 PSI", "T/SLAB EL. +10'-8\"", "SLAB EDGE PER SECTION 3/S-501"]:
        j = _one(t)
        # ruled 2026-12-22: the answer stands on it, so it can be opened; it has no unmarked number, so it is not counted
        pq = j.screen()[0]
        assert j.qs[0]["state"] == "settled" and pq["notes"] == [] and [n["quote"] for n in pq["also_notes"]] == [t], (t, pq)


def test_b4_no_thickness_is_printed_only_when_nothing_was_left_unread():
    pages = [{"sheet_number": "S-203", "sheet_title": S3[1], "_id": "p3", "discipline": "ST"}]
    said = lambda j: j.built["not_asked"][0]["why"]       # ruled 2026-12-22: no head and no figure: not asked, and it says why
    assert "found no slab note on it" in said(Job().build([], [iv(2, 3)], pages=pages)) and "S-203" in said(Job().build([], [iv(2, 3)], pages=pages))
    for t in SWALLOWED[:4] + ["SLAB ZONE 7"]:
        j = Job().build([rec(*S3[:2], t, "p3")], [iv(2, 3)], pages=pages)
        assert all("no slab thickness is printed" not in x["why"] for x in j.built["not_asked"]), (t, j.built["not_asked"])
    assert "No structural plan for this floor was found" in said(Job().build([], [iv(2, 3)]))


def test_b5_two_asks_on_one_page_survive_whatever_the_order():
    s = ("S-202", "2ND FLOOR FRAMING PLAN", "p2")
    a, b = rec(*s[:2], '10" THK. SLAB AT CORE', "p2"), rec(*s[:2], '12" THK. SLAB AT 3RD FLOOR LOBBY', "p2")
    good = [note("S-202", 2, 8, "p2"), note("S-203", 3, 8, "p3")]
    got = []
    for order in ([a, b], [b, a]):
        j = Job().build(good + order, [iv(1, 2), iv(2, 3)])
        got.append([(q["floor"], q["state"], sorted(u["quote"] for u in q["unread_structural"])) for q in j.qs])
    assert got[0] == got[1] and all(state == "ask" for _f, state, _u in got[0]), got


def test_b5b_a_bare_number_beside_an_empty_head_is_asked():
    rows = [rec(*S3[:2], "SLAB THICKNESS AT FLOOR, U.O.N.:", "p3", bbox=[100, 100, 300, 112]), rec(*S3[:2], "10", "p3", bbox=[305, 100, 320, 112])]
    facts, lost = dh.slab_facts_ex(rows, neighbour_pages={"p3"})
    assert all(f["seen_only"] for f in facts) and [u["why"] for u in lost] == ["note"], lost      # offered, never read


def test_b6_property_every_record_with_an_unaccounted_number_is_read_or_shown():
    words = ["SLAB", "DECK", "TOPPING", "PLANK", "FILL"]
    frames = ['{w} {n}"', '{n}" {w}', '{w} W/ {n}" NWC', 'NOTE {n}" {w}', '{w} TYPE {n}" TYP.', '{n}-INCH {w}', '{n}IN {w}', '{n}00MM {w}',
              '{w} DEPTH = {n}', "{w} 0'-{n}\"", '{w} ({n}) DEEP', '{n} {w} ANCHORS', '{w} {n}″ U.O.N.']
    for seed in range(600):
        rng = random.Random(seed)
        t = rng.choice(frames).format(w=rng.choice(words), n=rng.choice([3, 4, 6, 9, 10, 12]))
        j = _one(t)
        q = j.qs[0]
        listed = any(u["quote"] == t.replace("″", '"') for u in q["other_notes"])
        asked = q["state"] != "settled" or bool(q["unread_structural"])
        assert listed or asked, (seed, t, q["state"])


# ══ INVARIANT C: no answer is lost ═══════════════════════════════════════════════════════════════════════════════

def test_c1_not_sure_after_a_no_keeps_the_rejection():
    j = Job().build([note("S-202", 2, 8)])
    j.answer(j.plan()["asks"][0], dh.NOT_SURE)
    assert j.states() == ["ask"]
    j.answer(j.plan()["asks"][0], dh.NOT_SURE)
    assert j.states() == ["ask"] and not any(a.get("proposal") for a in j.plan()["asks"])
    assert all(e.get("rejected_slab_in") == 8.0 for d in j.a.values() for e in d["floors"])


def test_c2_property_a_rejection_stands_until_a_thickness_is_picked():
    for seed in range(200):
        rng = random.Random(seed)
        j = Job().build([note("S-202", 2, 8), arch("8.5")])
        rejected = False
        for _ in range(6):
            ask = j.plan()["asks"]
            q = ask[0] if ask else j.qs[0]
            choice = rng.choice([dh.NOT_SURE, dh.NOT_SURE, q["options"][0]["id"]])
            was_proposal = bool(q.get("proposal"))
            j.answer(q, choice)
            if choice != dh.NOT_SURE:
                rejected = False
            elif was_proposal:
                rejected = True
            if rejected:
                assert j.states() == ["ask"], seed


def _routes():
    from tests import test_deck_height_routes as R
    return R


def _app(h):
    R = _routes()
    server = R.server
    return server, R


async def _two(h, q, choices, revs):
    """two posts in flight together: each reads the stored answer before either writes"""
    R = _routes()
    server = R.server
    import httpx
    col = h.db[dh.COLLECTION]
    f0, i0 = col.find_one, col.insert_one

    async def slow(*a, **k):
        r = await f0(*a, **k)
        await asyncio.sleep(0.05)
        return r

    async def unique(doc, **k):                  # Mongo's unique _id, which the shared fake does not enforce
        from pymongo.errors import DuplicateKeyError
        if any(d.get("_id") == doc.get("_id") for d in col.docs):
            raise DuplicateKeyError("E11000 duplicate key")
        return await i0(doc, **k)
    col.find_one, col.insert_one = slow, unique
    server._DECK_BUILT.clear()

    def tok(w):
        return server.create_token(str(h.users[w]["_id"]), h.users[w]["email"], h.users[w]["role"], company_id=R.CO)
    try:
        with patch.object(server, "db", h.db), patch.object(server, "_deck_build", h._build):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://t") as c:
                def post(w, ch):
                    return c.post(f"/api/projects/{R.PROJ}/deck-height-questions/{q['id']}/answer",
                                  headers={"Authorization": "Bearer " + tok(w)},
                                  json={"choice": ch, "evidence": q["evidence"], "floor_revs": revs})
                return await asyncio.gather(post("admin", choices[0]), post("pm_full", choices[1]))
    finally:
        col.find_one, col.insert_one = f0, i0


def _listed(R, h):
    return R.run(h.send("admin", "GET", "deck-height-questions")).json()["questions"]


def _post(R, h, who, q, choice, revs=None, evidence=None):
    return R.run(h.again(who, "POST", f"deck-height-questions/{q['id']}/answer",
                         json={"choice": choice, "evidence": evidence or q["evidence"], "floor_revs": revs or q["floor_revs"]}))


def test_c3_of_two_concurrent_first_answers_exactly_one_is_saved_and_the_other_is_told():
    R = _routes()
    h = R.Harness()
    q = next(x for x in _listed(R, h) if x["proposal"])
    a, b = R.run(_two(h, q, ("not_sure", "o1"), q["floor_revs"]))
    assert sorted([a.status_code, b.status_code]) == [200, 409], (a.text, b.text)
    assert len(h.db[dh.COLLECTION].docs) == 1 and h.db[dh.COLLECTION].docs[0]["rev"] == 1
    loser = a if a.status_code == 409 else b
    assert loser.json()["code"] == "answered_by_other" and loser.json()["detail"].startswith("Someone else just answered this, so your answer was not saved.")


def test_c4_of_two_concurrent_changes_to_one_revision_exactly_one_is_saved():
    R = _routes()
    h = R.Harness()
    q = next(x for x in _listed(R, h) if x["proposal"])
    first = _post(R, h, "admin", q, "o1")
    assert first.status_code == 200
    a, b = R.run(_two(h, q, ("not_sure", "o1"), first.json()["floor_revs"]))
    assert sorted([a.status_code, b.status_code]) == [200, 409], (a.text, b.text)
    assert h.db[dh.COLLECTION].docs[0]["rev"] == 2


def test_c5_a_post_that_does_not_echo_what_it_showed_is_told_to_refresh():
    R = _routes()
    h = R.Harness()
    qs = _listed(R, h)
    assert qs and all(x["floor_revs"] and x["evidence"] for x in qs)
    import httpx
    server = R.server
    tok = server.create_token(str(h.users["admin"]["_id"]), h.users["admin"]["email"], "admin", company_id=R.CO)

    async def raw():
        with patch.object(server, "db", h.db), patch.object(server, "_deck_build", h._build):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://t") as c:
                return await c.post(f"/api/projects/{R.PROJ}/deck-height-questions/{qs[0]['id']}/answer",
                                    headers={"Authorization": "Bearer " + tok}, json={"choice": "o1", "rev": 0})
    r = R.run(raw())
    assert r.status_code == 409 and r.json()["code"] == "refresh" and r.json()["detail"].startswith("Please close and reopen")
    assert h.db[dh.COLLECTION].docs == []


def test_c6_an_answer_to_a_floor_someone_else_saved_names_who_answered():
    R = _routes()
    h = R.Harness()
    q = next(x for x in _listed(R, h) if x["proposal"])
    no = _post(R, h, "admin", q, "not_sure")
    ask = next(x for x in _listed(R, h) if x["rejected"])
    assert _post(R, h, "pm_full", ask, "o1").status_code == 200
    r = _post(R, h, "admin", q, "o1", revs=no.json()["floor_revs"])
    assert r.status_code == 409 and r.json()["detail"].startswith("Someone else just answered this, so your answer was not saved. Pm_Full chose"), r.text
