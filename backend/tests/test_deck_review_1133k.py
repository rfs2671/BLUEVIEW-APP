"""Independent review of f3fa5991 (2026-12-22): 5 P1s and 7 P2s. Each reproduction, then two properties.

  1  answers are stored per storey interval in one document per project, saved by compare-and-set
  2  the screen echoes what it showed
  3  evidence is the TEXT of the slab records, spelling normalized
  4  one rule for what may be ignored
"""
from __future__ import annotations

import asyncio
import random
import re
from datetime import datetime, timedelta, timezone
from fractions import Fraction

import pytest

from lib import plan_deck_height as dh
from tests import test_deck_review_1133g as G
from tests.test_deck_review_1133g import Job, arch, iv, note, rec, typical

S3 = ("S-203", "3RD FLOOR FRAMING PLAN", "p3")
S3P = [{"sheet_number": "S-203", "sheet_title": S3[1], "_id": "p3", "discipline": "ST"}]
N8 = 'SLAB THICKNESS AT FLOOR, U.O.N.: 8"'
T0 = datetime(2026, 12, 22, 10, tzinfo=timezone.utc)


def st(text, **kw):
    return dict(rec(*S3[:2], text, "p3"), **kw)


def _answered(before, ivs=None, pages=S3P):
    ivs = ivs or [iv(2, 3)]
    j = Job().build(before, ivs, pages)
    asks = j.plan()["asks"]
    assert asks, j.built["not_asked"]
    j.answer(asks[0], "o1")
    assert j.applied()[0] is not None
    return j, ivs


def _applied_after(before, after, pages=S3P):
    j, ivs = _answered(before, pages=pages)
    j.build(after, ivs, pages)
    return j.applied()[0]


A = arch(8)
LONG = "GENERAL NOTES | " + "CONTRACTOR SHALL VERIFY ALL CONDITIONS IN THE FIELD. " * 9
CHANGES = {
    "a second unread note changes": ([A, st('PROVIDE 12" SLAB AT CORE'), st('PROVIDE 10" SLAB AT LOBBY')],
                                     [A, st('PROVIDE 12" SLAB AT CORE'), st('PROVIDE 14" SLAB AT LOBBY')]),
    "a second unread note is added": ([A, st('PROVIDE 12" SLAB AT CORE')], [A, st('PROVIDE 12" SLAB AT CORE'), st('PROVIDE 14" SLAB TYPICAL')]),
    "added beside a read note": ([st(N8), st('PROVIDE 12" SLAB AT CORE')], [st(N8), st('PROVIDE 12" SLAB AT CORE'), st('PROVIDE 14" SLAB TYPICAL')]),
    "a figure past character 400": ([A, st(LONG + 'PROVIDE 10" SLAB AT LOBBY')], [A, st(LONG + 'PROVIDE 14" SLAB AT LOBBY')]),
    "the same figure, another scope": ([A, st('PROVIDE 10" SLAB AT CORE ONLY')], [A, st('PROVIDE 10" SLAB THROUGHOUT 3RD FLOOR')]),
    "another scope beside a read note": ([st(N8), st('10" THK. SLAB AT CORE')], [st(N8), st('10" THK. SLAB AT ALL APARTMENTS')]),
    "a note's words": ([st(N8), st("SLAB ZONE 7")], [st(N8), st("SLAB ZONE 7 IS PRECAST")]),
    "half to three quarters": ([A, st("PROVIDE 8½\" SLAB AT CORE")], [A, st("PROVIDE 8¾\" SLAB AT CORE")]),
    "half to whole": ([A, st("PROVIDE 8½\" SLAB")], [A, st('PROVIDE 8" SLAB')]),
    "two figures swapped": ([A, st('SLAB 8" AT CORE, 10" AT APARTMENTS')], [A, st('SLAB 10" AT CORE, 8" AT APARTMENTS')]),
}
SPELLING = {
    "order of two asks": ([A, st('PROVIDE 12" SLAB AT CORE'), st('PROVIDE 10" SLAB AT LOBBY')], [A, st('PROVIDE 10" SLAB AT LOBBY'), st('PROVIDE 12" SLAB AT CORE')]),
    "spaces in a figure": ([A, st('PROVIDE 8 1/2" SLAB AT CORE')], [A, st('PROVIDE 8  1/2 " SLAB AT CORE')]),
    "hyphenated mixed number": ([A, st('PROVIDE 8-1/2" SLAB AT CORE')], [A, st('PROVIDE 8 1/2" SLAB AT CORE')]),
    "unicode fraction": ([A, st('PROVIDE 8.5" SLAB AT CORE')], [A, st("PROVIDE 8½\" SLAB AT CORE")]),
    "bar inch mark": ([A, st('PROVIDE 10" SLAB W/ #5@12" O.C.')], [A, st('PROVIDE 10" SLAB W/ #5@12 O.C.')]),
    "sheet .00": ([st(N8)], [st(N8, sheet_number="S-203.00")]),
    "sheet without dash": ([st(N8)], [st(N8, sheet_number="S203")]),
    "sheet spaced": ([st(N8)], [st(N8, sheet_number="S - 203")]),
    "thousands comma": ([st(N8), st("SLAB ZONE 7, 5000 PSI")], [st(N8), st("SLAB ZONE 7, 5,000 PSI")]),
    "two apostrophes": ([A, st('PROVIDE 10" SLAB AT CORE')], [A, st("PROVIDE 10'' SLAB AT CORE")]),
    "abbreviation dots": ([A, st('PROVIDE 10" SLAB U.O.N.')], [A, st('PROVIDE 10" SLAB UON')]),
}


@pytest.mark.parametrize("name", sorted(CHANGES))
def test_k1_a_change_on_the_drawings_is_asked_again(name):
    before, after = CHANGES[name]
    assert _applied_after(before, after) is None


@pytest.mark.parametrize("name", sorted(SPELLING))
def test_k1_a_change_of_spelling_is_not(name):
    before, after = SPELLING[name]
    assert _applied_after(before, after) is not None


SWALLOWABLE = ["8'' SLAB TYP.", "10'' CONCRETE SLAB", "CONC. SLAB 10'' TYP.", "SLAB SHALL BE 10'' U.O.N.", "8’’ SLAB",
               'SLAB t=10" TYP. EXCEPT AT STAIRS', 'CONC. SLAB T = 10", SEE ARCH. FOR STAIR OPENINGS', 'FIRST FLOOR SLAB ABOVE GRADE 10" THK.',
               "SLAB PER PLAN 8''", "SLAB SEE PLAN 10''", "SLAB THICKNESS PER NOTE 10''", "SLAB 10 S-202.00", "CONC. SLAB S-501.00 10",
               "SLAB 8' TYP.", "T/SLAB 10''", "SLAB TYPE 10''", "SLAB 8“ TYP.", "SLAB 1'-2\"", 'SLAB @ 10" OC', "SLAB=8\"",
               "SLAB 8 INCHES", "EIGHT INCH SLAB", "SLAB 8 THICK", "NOTE 10 THK. SLAB AT CORRIDOR", 'SLAB S1: 8', "SCHEDULE 2 | SLAB MARK | THK | S1 | 10 | S2 | 12",
               'SLAB 10" = 1\'-0" SCALE', 'STAIR SLAB THICKNESS 8" & CORRIDOR', 'SLAB D = 10"', 'TOPPING 2"', 'PLANK 8"', '8" GYP. SLAB',
               'SLAB 10" DIA', "250 SLAB", "SLAB L/10\"", "SLAB 7' - 10\"", "2 HR SLAB 8''", 'SLAB @ 8" EA. BAY']


@pytest.mark.parametrize("text", SWALLOWABLE)
def test_k2_no_figure_is_swallowed(text):
    j = G._one(text)
    q = j.qs[0]
    assert q["state"] != "settled" or q["unread_structural"] or any(u["quote"] == dh._q({"quote": text}) for u in q["other_notes"]), q


@pytest.mark.parametrize("text", ['SLAB REINFORCEMENT #5@12" O.C.', "SLAB CONCRETE 6000 PSI", "SLAB CONCRETE f'c = 4,000 PSI", "SLAB REBAR GRADE 60",
                                  "SLAB SEE 3/S-501", "T.O. SLAB EL. +10'-8\"", "SLAB POUR 50% COMPLETE", "SLAB REINF. #4 BARS"])
def test_k2_a_number_with_its_own_non_length_marker_may_be_ignored(text):
    assert dh.unmarked_numbers(text, prefixes=("S",)) == []      # a sheet id only by this set's own sheet letters


@pytest.mark.parametrize("text", ['10"', "SLAB 10", "GRADE 10", 'GRADE 60"', "SLAB 8 PSF", "SLAB S 10", "- 10\"", 'SLAB @ 12" O.C.', "NOTE 3", "SLAB 12 O.C."])
def test_k2_every_other_number_may_not(text):
    assert dh.unmarked_numbers(text) != []


def test_k3_every_note_that_is_not_read_is_listed_on_the_question():
    j = Job().build([st(N8), st('PROVIDE 12" SLAB AT CORE'), st('PROVIDE 14" SLAB TYPICAL')], [iv(2, 3)], S3P)
    pq = j.screen()[0]
    assert {n["quote"] for n in pq["notes"]} == {'PROVIDE 12" SLAB AT CORE', 'PROVIDE 14" SLAB TYPICAL'}
    assert pq["notes_line"] == "2 other slab notes on these sheets"


@pytest.mark.parametrize("title", ["FRAMING PLAN", "SLAB PLAN", "MEZZANINE FRAMING PLAN", "3RD FLOOR & MEZZANINE FRAMING PLAN", "", None,
                                   "UPPER FLOORS FRAMING PLAN", "PLAN", "FLOOR FRAMING PLAN", "FRAMING PLANS", "STRUCTURAL PLAN", "3RD FLOOR",
                                   "3RD FLOOR FRAMING PLAN", "LEVEL 3 FRAMING PLAN"])
def test_k3_a_plan_the_app_cannot_tie_to_a_floor_is_named(title):
    pages = [{"sheet_number": "S-203", "sheet_title": title, "_id": "p3", "discipline": "ST"}]
    why = Job().build([], [iv(2, 3)], pages).built["not_asked"][0]["why"]     # ruled 2026-12-22: no head, no figure: named, not asked
    assert "no slab thickness is printed" not in why and "S-203" in why, why


def test_k3_the_words_for_an_untied_sheet():
    pages = [{"sheet_number": "S-203", "sheet_title": "FRAMING PLAN", "_id": "p3", "discipline": "ST"}]
    why = Job().build([], [iv(2, 3)], pages).built["not_asked"][0]["why"]
    assert "S-203 is a structural plan, but the app could not tell which floor it is." in why, why


def test_k3_lost_keeps_every_note():
    _f, un = dh.slab_facts_ex([st('PROVIDE 12" SLAB AT CORE'), st('PROVIDE 14" SLAB TYPICAL')], storeys=["FLOOR_3"])
    assert {u["quote"] for u in un if u["why"] != "other"} == {'PROVIDE 12" SLAB AT CORE', 'PROVIDE 14" SLAB TYPICAL'}


# ── through the route ───────────────────────────────────────────────────────

def _routes():
    from tests import test_deck_height_routes as R
    return R


def _list(R, h, who="admin"):
    R.server._DECK_BUILT.clear()
    return R.run(h.again(who, "GET", "deck-height-questions")).json()["questions"]


def _post(R, h, who, q, choice, **over):
    body = {"choice": choice, "evidence": q.get("evidence"), "floor_revs": q.get("floor_revs"), "rev": q.get("rev"), "floors": q.get("floor_keys")}
    body.update(over)
    return R.run(h.again(who, "POST", f"deck-height-questions/{q['id']}/answer", json=body))


def _after(q, response):
    return dict(q, floor_revs=response.json().get("floor_revs"), rev=response.json().get("rev"))


def _heights(R, h):
    built = R.run(h._build(str(R.PROJ)))[0]["questions"]
    answers = {str(d["_id"]): d for d in h.db[dh.COLLECTION].docs}
    return {q["floor"]: (lambda a: a and a["height_text"])(dh.applied(q, answers)) for q in built}


def _two_options(R):
    h = R.Harness()
    h.slabs = R.U.SLABS + [dict(r, quote=r["quote"].replace('8.5"', '9"'), sheet_number="A-402.00", page_id="zz")
                           for r in R.U.SLABS if r["record_type"] == "schedule"]
    return h


def test_k4_an_answer_is_never_replaced_by_someone_who_did_not_see_it():
    R = _routes()
    h = _two_options(R)
    # one READ structural figure for the 1st and 7th floors' slabs: they are one question (options alone never group floors)
    h.slabs = h.slabs + [R.U.rec('SLAB THICKNESS AT FLOOR, U.O.N.: 8"', "S-206.00", "2ND FLOOR & ROOF FRAMING PLAN", page="s206")]
    g = next(q for q in _list(R, h) if len(q["floor_keys"]) > 1)
    first = _post(R, h, "admin", g, "o1")
    assert first.status_code == 200, first.text
    # what was saved for both floors is one question in the list too: it is corrected for both
    saved, = [q for q in _list(R, h, "pm_full") if set(q["floor_keys"]) == set(g["floor_keys"])]
    assert saved["answer"] == "yes" and _post(R, h, "pm_full", saved, "o2").status_code == 200
    theirs = _heights(R, h)["1st floor"]
    # Ann goes Back on the group: its floors were saved since, so nothing is written, on either floor
    before = _heights(R, h)
    stale = _post(R, h, "admin", _after(g, first), "o1")
    assert stale.status_code == 409 and stale.json().get("code") == "answered_by_other" and "Pm_Full" in stale.json()["detail"], stale.text
    assert _heights(R, h) == before and _heights(R, h)["1st floor"] == theirs


@pytest.mark.parametrize("added", ['14" THK. SLAB AT ALL APARTMENTS', "SLAB SHALL BE FOURTEEN INCHES (14) DEEP"])
def test_k6_a_note_added_between_the_look_and_the_tap_refuses_the_tap(added):
    R = _routes()
    h = R.Harness()
    q = next(x for x in _list(R, h) if x["proposal"])
    sheet = next(r for r in R.U.SLABS if str(r.get("sheet_number")).startswith("S-202"))
    h.slabs = R.U.SLABS + [dict(sheet, quote=added, record_type="note", ordinal=99)]
    h.db["plan_records"].docs.append({"_id": R.ObjectId(), "project_id": str(R.PROJ), "quote": "y", "created_at": "2026-12-30"})
    r = _post(R, h, "admin", q, "o1")
    assert r.status_code == 409 and r.json().get("code") == "drawings_changed", r.text
    assert h.db[dh.COLLECTION].docs == []


def _lv(a, at, b, bt, inches):
    ft, i = divmod(inches, 12)
    return {"from": a, "to": b, "from_token": at, "to_token": bt, "inches": Fraction(inches), "text": f"{ft}'-{i}\""}


@pytest.mark.parametrize("second", [130, 124])
def test_k7_two_levels_that_share_a_token_are_two_answers(second):
    ivs = [_lv("LOWER ROOF", "ROOF", "MAIN ROOF", "ROOF", 124), _lv("MAIN ROOF", "ROOF", "BULKHEAD", "BULKHEAD", second)]
    recs = [rec("S-207", "ROOF FRAMING PLAN", 'SLAB THICKNESS AT ROOF, U.O.N.: 8"', "r1"),
            rec("S-208", "BULKHEAD FRAMING PLAN", 'SLAB THICKNESS, U.O.N.: 8"', "r2")]
    j = Job().build(recs, ivs)
    for _ in range(3):
        asks = j.plan()["asks"]
        if not asks:
            break
        j.answer(asks[0], asks[0]["options"][0]["id"])
    assert j.plan()["asks"] == [] and all(a is not None for a in j.applied()), j.states()


def test_k8_a_changed_floor_to_floor_asks_again_and_never_offers_the_old_height():
    j = G._yes([note("S-202", 2, 8)])
    j.build([note("S-202", 2, 8)], [iv(1, 2, 130)])
    pq = j.screen()[0]
    assert j.applied() == [None] and not pq["conflict"] and "floor to floor is now 10'-10\"" in pq["changed"]
    assert "9'-8\"" not in [o["detail"] for o in pq["options"]] and "9'-8\"" not in pq["where"]
    assert pq["earlier_option"] == pq["options"][0]["id"]


def test_k8_a_rejection_is_not_spread_to_a_floor_nobody_said_no_to():
    ivs = [iv(1, 2), iv(2, 3)]
    extra = rec("S-203", "3RD FLOOR FRAMING PLAN", 'PROVIDE 12" SLAB AT CORE', "S-203")
    j = Job().build([note("S-202", 2, 8), note("S-203", 3, 8), extra], ivs)
    j.answer(next(q for q in j.plan()["asks"] if q.get("proposal")), dh.NOT_SURE)
    rejected = [x for x in j.screen() if "was not right" in x["changed"]]
    assert len(rejected) == 1 and rejected[0]["floor"] == "the 1st floor", [(x["floor"], x["changed"]) for x in j.screen()]
    assert all("was not right" not in x["changed"] for x in j.screen() if x["floor"] != "the 1st floor")


def test_k9_changed_drawings_are_not_called_someone_elses_answer():
    R = _routes()
    h = R.Harness()
    q = next(x for x in _list(R, h) if x["proposal"])
    first = _post(R, h, "admin", q, "o1")
    assert first.status_code == 200
    h.slabs = [dict(r, quote=r["quote"].replace('U.O.N.: 8"', 'U.O.N.: 12"')) for r in R.U.SLABS]
    h.db["plan_records"].docs.append({"_id": R.ObjectId(), "project_id": str(R.PROJ), "quote": "y", "created_at": "2026-12-31"})
    r = _post(R, h, "admin", _after(q, first), "o1")
    assert r.status_code == 409 and r.json().get("code") == "drawings_changed" and "Someone else" not in r.json()["detail"], r.text


def test_k9_a_retry_after_a_lost_response_is_200_and_writes_nothing_more():
    R = _routes()
    h = R.Harness()
    q = next(x for x in _list(R, h) if x["proposal"])
    a = _post(R, h, "admin", q, "o1")
    b = _post(R, h, "admin", q, "o1")
    assert a.status_code == b.status_code == 200, (a.text, b.text)
    assert b.json()["floor_revs"] == a.json()["floor_revs"] and h.db[dh.COLLECTION].docs[0]["rev"] == 1
    # another person's same tap from the same screen is not a retry
    assert _post(R, h, "pm_full", q, "o1").status_code == 409


def test_a_save_of_another_floor_in_between_is_retried_and_both_are_kept():
    R = _routes()
    h = R.Harness()
    qs = _list(R, h)
    assert len(qs) == 3
    col = h.db[dh.COLLECTION]
    find0, insert0 = col.find, col.insert_one
    other = {}

    async def unique(doc, **k):                 # Mongo's unique _id; and the other floors' save lands just before this insert
        from pymongo.errors import DuplicateKeyError
        if not other:
            built = (await h._build(str(R.PROJ)))[0]["questions"]
            d, _ = dh.write_answer(str(R.PROJ), R.CO, None, built, {}, "o1", question_id=qs[1]["id"], evidence=qs[1]["evidence"],
                                   floor_revs=qs[1]["floor_revs"], user_id="x", name="Bo", role="pm", now=T0)
            other.update(d)
            await insert0(d)
        if any(x.get("_id") == doc.get("_id") for x in col.docs):
            raise DuplicateKeyError("E11000 duplicate key")
        return await insert0(doc, **k)
    col.insert_one = unique
    r = _post(R, h, "admin", qs[0], "o1")
    assert r.status_code == 200, r.text
    assert len(col.docs) == 1 and col.docs[0]["rev"] == 2 and len(col.docs[0]["floors"]) == len(qs[0]["floor_keys"]) + len(qs[1]["floor_keys"])


def test_rows_of_an_earlier_version_are_read_and_never_written():
    R = _routes()
    h = R.Harness()
    q = next(x for x in _list(R, h) if x["proposal"])
    old = {"_id": q["id"], "project_id": str(R.PROJ), "answer": dh.PICK, "picked_inches": 116.0, "picked_text": "9'-8\"", "floor_to_floor_in": 124.0,
           "level_token": "FLOOR_2", "level": "2ND FLOOR", "floor_keys": ["FLOOR_2"], "answered_by_name": "Roy", "answered_at": T0}
    h.db[dh.COLLECTION].docs.append(dict(old))
    seen = next(x for x in _list(R, h) if x["proposal"])
    assert seen["changed"].startswith('Roy said 8"') and set(seen["floor_revs"].values()) == {0}
    assert _post(R, h, "admin", seen, "o1").status_code == 200
    docs = h.db[dh.COLLECTION].docs
    assert docs[0] == old and len(docs) == 2 and docs[1]["_id"] == dh.floors_doc_id(R.PROJ)


# ══ property: evidence. The oracle is the MUTATION made to the raw records, never the product's own evidence function ══
_FRAMES = ['PROVIDE {n}" SLAB AT CORE', '{n}" THK. SLAB AT LOBBY', "SLAB ZONE {n}", "SLAB CONCRETE {n},000 PSI", 'SLAB {n}" AT CORE, {m}" AT APTS',
           "COMPACTED FILL IN {n} LIFTS", 'PROVIDE {n} 1/2" SLAB U.O.N.', 'SLAB REINF. #5@{m}" O.C.']


def _drawing(rng):
    recs = [note("S-202", 2, rng.choice([8, 10]))]
    for _ in range(rng.randrange(1, 4)):
        n, m = rng.sample([3, 4, 6, 7, 9, 12, 14], 2)
        recs.append(rec("S-202", "2ND FLOOR FRAMING PLAN", rng.choice(_FRAMES).format(n=n, m=m), "S-202"))
    return recs


def _could_matter(recs):
    return sorted(r["quote"] for r in recs)          # the evidence never interprets: every one of them is part of it


def _change(rng, recs):
    """one real change to the drawing"""
    recs = [dict(r) for r in recs]
    kind = rng.choice(["digit", "add", "remove", "swap"])
    i = rng.randrange(len(recs))
    if kind == "swap":
        two = [k for k, r in enumerate(recs) if len(re.findall(r"\d+", r["quote"])) >= 2]
        if two:
            i = rng.choice(two)
            a, b = list(re.finditer(r"\d+", recs[i]["quote"]))[:2]
            q = recs[i]["quote"]
            if a.group(0) != b.group(0):
                recs[i]["quote"] = q[:a.start()] + b.group(0) + q[a.end():b.start()] + a.group(0) + q[b.end():]
                return "swap", recs
        kind = "digit"
    if kind == "digit":
        at = rng.choice([m.start() for m in re.finditer(r"\d", recs[i]["quote"])])
        q = recs[i]["quote"]
        recs[i]["quote"] = q[:at] + rng.choice([d for d in "123456789" if d != q[at]]) + q[at + 1:]
    elif kind == "add":
        recs.append(rec("S-202", "2ND FLOOR FRAMING PLAN", f"SLAB NOTE {rng.randrange(2, 90)} AT EDGE", "S-202"))
    else:
        recs.pop(i)
    return kind, recs


def _respell(rng, recs):
    """the same drawing read again: other ids, another order, other spellings of the same marks"""
    def one(t):
        for a, b in rng.sample([('"', "''"), ('"', "”"), (" 1/2", "½"), ("U.O.N.", "UON"), ("O.C.", "OC"), ("THK.", "THK"), (",000", "000"),
                                ('" ', ' " '), ("@", " @ "), (" ", "  ")], 4):
            t = t.replace(a, b)
        return t
    out = [dict(r, quote=one(r["quote"]), page_id="n" + r["page_id"], file_hash="h9", id=f"x{k}",
                sheet_number=rng.choice(["S-202", "S202", "S-202.00", "S - 202"])) for k, r in enumerate(recs)]
    rng.shuffle(out)
    return out


@pytest.mark.parametrize("real", [True, False])
def test_property_asked_again_for_a_real_change_and_only_then(real):
    seen = 0
    for seed in range(500):
        rng = random.Random(seed)
        before = _drawing(rng)
        j = Job().build(before)
        asks = j.plan()["asks"]
        if not asks:
            continue
        j.answer(asks[0], asks[0]["options"][0]["id"])
        if j.applied() == [None]:
            continue
        if real:
            kind, after = _change(rng, before)
        else:
            kind, after = "spelling", _respell(rng, before)
        j.build(after)
        seen += 1
        applied = any(x is not None for x in j.applied())        # no question left: nothing is applied either
        # ruled 2026-12-22: a note whose only numbers carry their own marker (a strength, a bar callout) cannot matter
        matters = real and _could_matter(before) != _could_matter(after)
        assert applied != matters, (seed, kind, [r["quote"] for r in before], [(r["sheet_number"], r["quote"]) for r in after])
    assert seen > 200, seen


# ══ property: two people, groups and single floors, stale screens: every 200 stays visible or is replaced by one who saw it ══

def _drawn():
    ivs = [iv(1, 2), iv(2, 3), iv(3, 4)]
    recs = [note("S-202", 2, 8), note("S-203", 3, 8), note("S-204", 4, 8), arch("8.5")]
    return Job().build(recs, ivs)


def _floors(doc):
    return {e["key"]: (e["rev"], e["answer"], e.get("height_in"), e["answered_by"]) for e in (doc or {}).get("floors") or []}


def _screen(j, answers):
    plan = dh.plan_asks("p", j.qs, answers)
    shown = plan["asks"] + [q for q, _r in plan["answered"]]
    return [dh.person_question(q, answers) for q in shown]


def test_property_every_saved_answer_stays_or_is_replaced_by_someone_who_saw_it():
    did = refused = 0
    for seed in range(300):
        rng = random.Random(seed)
        j = _drawn()
        answers, held, kept = {}, {}, {}
        doc_id = dh.floors_doc_id("p")
        for step in range(14):
            who = rng.choice(["Ann", "Bo"])
            if who not in held or rng.random() < 0.3:
                held[who] = (_screen(j, answers), _floors(answers.get(doc_id)))
                continue
            screen, saw = held[who]
            q = rng.choice(screen)
            choice = rng.choice([o["id"] for o in q["options"]] + [dh.NOT_SURE])
            before = _floors(answers.get(doc_id))
            try:
                doc, changed = dh.write_answer("p", "c", answers.get(doc_id), j.qs, answers, choice, question_id=q["id"], evidence=q["evidence"],
                                               floor_revs=q["floor_revs"], user_id=who, name=who, role="admin", now=T0 + timedelta(minutes=step))
            except dh.Refused as e:
                refused += 1
                assert e.code == "answered_by_other" and any(before.get(k) != saw.get(k) for k in q["floor_keys"]), (seed, step, e.code)
                continue
            after = _floors(doc)
            if changed:
                did += 1
                for k in q["floor_keys"]:
                    assert before.get(k) == saw.get(k), (seed, step, k, before.get(k), saw.get(k))
                assert {k: v for k, v in after.items() if k not in q["floor_keys"]} == {k: v for k, v in before.items() if k not in q["floor_keys"]}
                answers[doc_id] = doc
                saw.update({k: after[k] for k in q["floor_keys"]})
                q["floor_revs"] = {k: after[k][0] for k in q["floor_keys"]}
    assert did > 300 and refused > 100, (did, refused)


def test_property_a_rejection_groups_only_with_the_same_answer():
    for seed in range(200):
        rng = random.Random(seed)
        j = _drawn()
        said_no = {}
        for n in range(6):
            screen = j.plan()["asks"]
            if not screen:
                break
            q = rng.choice(screen)
            choice = rng.choice([dh.NOT_SURE, q["options"][0]["id"]])
            keys = dh.person_question(q, j.a)["floor_keys"]
            j.answer(q, choice)
            for k in keys:
                said_no.pop(k, None)
                if choice == dh.NOT_SURE:
                    said_no[k] = n
            for a in j.plan()["asks"]:
                shown = dh.person_question(a, j.a)
                if shown["rejected"]:
                    assert len({said_no.get(k) for k in shown["floor_keys"]}) == 1 and None not in {said_no.get(k) for k in shown["floor_keys"]}, (seed, n)
