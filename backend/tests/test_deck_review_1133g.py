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
        self.built = dh.build_questions("p", lv, facts, TYPES, unread=dh.unread_structural_safe(pages or [], facts, recs, unscoped=un))
        self.qs = self.built["questions"]
        return self

    def answer(self, q, choice, name="Ann"):
        self.n += 1
        q = dh.with_kept_option(q, self.a)
        if choice != dh.NOT_SURE:
            q = dh.carry_acknowledgement(q, self.a)
        d = dh.make_answer("p", "c", q, choice, user_id=name, name=name, role="admin", now=T0 + timedelta(minutes=self.n),
                           rev=(self.a.get(q["id"], {}).get("rev") or 0) + 1)
        self.a[d["_id"]] = d
        return d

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
    assert pq["answer"] is None and 'Ann said 8".' in pq["changed"] and 'S-212 now prints 10".' in pq["changed"], pq["changed"]


def test_a2_the_floor_to_floor_and_the_slab_growing_together_is_not_the_same_answer():
    j = _yes([note("S-202", 2, 8)])
    j.build([note("S-202", 2, 10)], [iv(1, 2, 126)])
    assert j.applied() == [None]
    pq = j.screen()[0]
    assert 'S-202 now prints 10" (it printed 8").' in pq["changed"] and "floor to floor is now 10'-6\"" in pq["changed"]


def test_a3_a_note_that_became_unreadable_and_a_revised_typical_plan_are_asked_again():
    j = _yes([note("S-202", 2, 8), arch(8)])
    j.build([rec("S-202", "2ND FLOOR FRAMING PLAN", 'SLAB THICKNESS: 10" AT EAST BAY', "S-202"), arch(8)])
    assert j.applied() == [None] and "S-202" in j.screen()[0]["changed"]
    j = Job().build([typical(8), arch(8)])
    j.answer(j.plan()["asks"][0], "o1")
    assert j.applied()[0] is not None
    j.build([typical(10), arch(8)])
    assert j.applied() == [None] and '10"' in j.screen()[0]["changed"]


def test_a4_a_plain_re_index_with_new_ids_asks_nothing():
    recs = [note("S-202", 2, 8), rec("S-202", "2ND FLOOR FRAMING PLAN", '8" SLAB TYP. SEE SECTION', "S-202"), arch("8.5")]
    j = _yes(recs)
    again = [dict(r, page_id="new-" + r["page_id"], file_id="f2", file_hash="h2", page_number=9, id="x%d" % i)
             for i, r in enumerate(reversed(recs))]
    j.build(again)
    assert j.states() == ["confirmed"] and j.screen() == []


def test_a5_an_answer_stored_before_this_change_is_asked_once_more_prefilled_and_kept():
    j = _yes([note("S-202", 2, 8)])
    legacy = {k: {kk: vv for kk, vv in v.items() if kk not in ("evidence", "picked_slab_in")} for k, v in j.a.items()}
    j.a = dict(legacy)
    assert j.applied() == [None]
    pq = j.screen()[0]
    assert pq["answer"] is None and pq["changed"] == 'Ann said 8". Please check it again.'
    assert pq["earlier_option"] == "o1"
    j.answer(j.plan()["asks"][0], "o1")
    assert j.applied()[0]["picked_inches"] == 116.0 and j.screen() == []
    assert all(j.a[k] == v or k in j.a for k, v in legacy.items()) and len(j.a) >= 1


def _random_drawing(rng):
    st = [note("S-202", 2, rng.choice([8, 10]))]
    if rng.random() < 0.5:
        st.append(note("S-212", 2, rng.choice([8, 10, 12])))
    if rng.random() < 0.5:
        st.append(arch(rng.choice([8, "8.5"])))
    if rng.random() < 0.3:
        st.append(rec("S-202", "2ND FLOOR FRAMING PLAN", f'SLAB THICKNESS: {rng.choice([6, 9])}" AT EAST BAY', "S-202"))
    if rng.random() < 0.3:
        st.append(rec("S-202", "2ND FLOOR FRAMING PLAN", f'{rng.choice([3, 5])}" SAND FILL', "S-202"))
    return st, [iv(1, 2, rng.choice([124, 126]))]


def _content(recs, ivs):
    return (sorted((r["sheet_number"], r["quote"]) for r in recs), [float(i["inches"]) for i in ivs])


def test_a_property_an_answer_is_applied_only_to_the_evidence_it_was_given_on():
    for seed in range(400):
        rng = random.Random(seed)
        r1, i1 = _random_drawing(rng)
        j = Job().build(r1, i1)
        asks = j.plan()["asks"]
        if not asks:
            continue
        j.answer(asks[0], asks[0]["options"][0]["id"])
        before = j.applied()
        r2, i2 = _random_drawing(rng)
        shuffled = [dict(r, page_id="z" + r["page_id"], file_hash="zz") for r in r2]
        rng.shuffle(shuffled)
        j.build(shuffled, i2)
        if _content(r1, i1) == _content(r2, i2):
            assert j.applied() == before or [a and a["picked_inches"] for a in j.applied()] == [a and a["picked_inches"] for a in before], seed
        else:
            ev1 = next(iter(next(iter(j.a.values()))["evidence"].values()))
            if j.applied() != [None]:
                assert j.qs[0]["evidence"] == ev1, (seed, r1, r2)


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
        assert pq["notes_line"] == "1 other slab note on these sheets" and pq["notes"][0]["quote"] == t


def test_b3_anchored_non_figures_are_not_listed():
    for t in ["SLAB REINFORCEMENT #5@12\" O.C.", "SLAB CONCRETE 6000 PSI", "T/SLAB EL. +10'-8\"", "SLAB EDGE PER SECTION 3/S-501"]:
        j = _one(t)
        assert j.qs[0]["other_notes"] == [] and j.qs[0]["state"] == "settled", (t, j.qs[0])


def test_b4_no_thickness_is_printed_only_when_nothing_was_left_unread():
    pages = [{"sheet_number": "S-203", "sheet_title": S3[1], "_id": "p3", "discipline": "ST"}]
    said = lambda j: j.built["not_asked"][0]["why"]
    assert "could not be read" in said(Job().build([], [iv(2, 3)], pages=pages)) and "S-203" in said(Job().build([], [iv(2, 3)], pages=pages))
    for t in SWALLOWED[:4] + ["SLAB ZONE 7"]:
        j = Job().build([rec(*S3[:2], t, "p3")], [iv(2, 3)], pages=pages)
        assert "no slab thickness is printed" not in said(j), (t, said(j))
    assert "no slab thickness is printed" in said(Job().build([], [iv(2, 3)]))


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
    assert not facts and [u["why"] for u in lost] == ["note"], lost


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
    assert all(d.get("rejected_proposal_in") == 116.0 for d in j.a.values())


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


async def _two(h, q, choices, rev, floors=None):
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
                                  headers={"Authorization": "Bearer " + tok(w)}, json={"choice": ch, "rev": rev})
                return await asyncio.gather(post("admin", choices[0]), post("pm_full", choices[1]))
    finally:
        col.find_one, col.insert_one = f0, i0


def _listed(R, h):
    return R.run(h.send("admin", "GET", "deck-height-questions")).json()["questions"]


def test_c3_of_two_concurrent_first_answers_exactly_one_is_saved_and_the_other_is_told():
    R = _routes()
    h = R.Harness()
    q = next(x for x in _listed(R, h) if x["proposal"])
    a, b = R.run(_two(h, q, ("not_sure", "o1"), 0))
    codes = sorted([a.status_code, b.status_code])
    assert codes == [200, 409], (a.text, b.text)
    assert len(h.db[dh.COLLECTION].docs) == 1 and h.db[dh.COLLECTION].docs[0]["rev"] == 1
    loser = a if a.status_code == 409 else b
    assert loser.json()["detail"].startswith("Someone else just answered this.")


def test_c4_of_two_concurrent_changes_to_one_revision_exactly_one_is_saved():
    R = _routes()
    h = R.Harness()
    q = next(x for x in _listed(R, h) if x["proposal"])
    assert R.run(h.again("admin", "POST", f"deck-height-questions/{q['id']}/answer", json={"choice": "o1", "rev": 0})).status_code == 200
    a, b = R.run(_two(h, q, ("not_sure", "o1"), 1))
    assert sorted([a.status_code, b.status_code]) == [200, 409], (a.text, b.text)
    assert h.db[dh.COLLECTION].docs[0]["rev"] == 2


def test_c5_every_deck_question_sends_a_rev_and_a_post_without_one_is_told_to_refresh():
    R = _routes()
    h = R.Harness()
    qs = _listed(R, h)
    assert qs and all(isinstance(x["rev"], int) for x in qs)
    import httpx
    server = R.server
    tok = server.create_token(str(h.users["admin"]["_id"]), h.users["admin"]["email"], "admin", company_id=R.CO)

    async def raw():
        with patch.object(server, "db", h.db), patch.object(server, "_deck_build", h._build):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://t") as c:
                return await c.post(f"/api/projects/{R.PROJ}/deck-height-questions/{qs[0]['id']}/answer",
                                    headers={"Authorization": "Bearer " + tok}, json={"choice": "o1"})
    r = R.run(raw())
    assert r.status_code == 409 and r.json()["detail"].startswith("Please close and reopen") and h.db[dh.COLLECTION].docs == []


def test_c6_an_answer_to_a_question_that_left_the_list_names_who_answered():
    R = _routes()
    h = R.Harness()
    q = next(x for x in _listed(R, h) if x["proposal"])
    R.run(h.again("admin", "POST", f"deck-height-questions/{q['id']}/answer", json={"choice": "not_sure", "rev": 0}))
    ask = next(x for x in _listed(R, h) if x["rejected"])
    assert R.run(h.again("pm_full", "POST", f"deck-height-questions/{ask['id']}/answer", json={"choice": "o1", "rev": 0})).status_code == 200
    r = R.run(h.again("admin", "POST", f"deck-height-questions/gone-id/answer",
                      json={"choice": "o1", "rev": 0, "floors": q["floor_keys"]}))
    assert r.status_code == 409 and r.json()["detail"].startswith("Someone else just answered this. Pm_Full chose"), r.text
