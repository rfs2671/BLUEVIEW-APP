"""PR #1133, delta review 2026-12-22. An answer stores a slab thickness and the evidence, never a height: the wall
height is today's floor to floor less that thickness. Floors share a question only when they share the source picture."""
from __future__ import annotations

import random
import re
from pathlib import Path

from lib import plan_deck_height as dh
from tests.test_deck_review_1133g import Job, arch, iv, note, rec

BACKEND = Path(__file__).resolve().parents[1]
ORD = {2: "2ND", 3: "3RD", 4: "4TH", 5: "5TH"}
NTH = {2: "2nd", 3: "3rd", 4: "4th"}


def title(n):
    return f"{ORD[n]} FLOOR FRAMING PLAN"


def head(sheet, t, page=None):
    """a slab note's head with no figure after it: the app cannot read the thickness"""
    return rec(sheet, t, "SLAB THICKNESS AT FLOOR, U.O.N.:", page or sheet, bbox=[100, 100, 300, 112])


def read(sheet, t, inches, page=None):
    return rec(sheet, t, f'SLAB THICKNESS AT FLOOR, U.O.N.: {inches}"', page or sheet)


def pages(recs):
    seen = {r["page_id"]: r for r in recs if r["discipline"] == "ST"}
    return [{"sheet_number": r["sheet_number"], "sheet_title": r["sheet_title"], "_id": p, "discipline": "ST"} for p, r in seen.items()]


def job(recs, ivs, j=None):
    return (j or Job()).build(recs, ivs, pages(recs))


def height(a):
    return None if a is None else a.get("height_in", a.get("picked_inches"))


def heights(j):
    return [height(a) for a in j.applied()]


def split(j, q):
    shown = dh.person_question(q, j.a)
    doc, _ = dh.write_answer("p", "c", j.a.get(dh.floors_doc_id("p")), j.qs, j.a, "split", question_id=q["id"],
                             evidence=shown["evidence"], floor_revs=shown["floor_revs"], user_id="Ann", name="Ann", role="admin",
                             now=__import__("datetime").datetime(2026, 12, 22, 23, tzinfo=__import__("datetime").timezone.utc))
    j.a[doc["_id"]] = doc


TWO = [head("S-203", title(3)), head("S-204", title(4))]
IVS = [iv(2, 3), iv(3, 4)]


# ── 1: never a stored height ───────────────────────────────────────────────────────────────────────────────────

def test_stored_heights_are_read_only_by_the_one_migration():
    src = (BACKEND / "lib" / "plan_deck_height.py").read_text(encoding="utf-8")
    a = src.index("_HEIGHTS = ")
    b = src.index("\ndef ", src.index("def from_stored") + 10)
    assert "picked_inches" in src[a:b]
    others = {"lib/plan_deck_height.py": src[:a] + src[b:]}
    for p in list((BACKEND / "lib").glob("*.py")) + [BACKEND / "server.py"]:
        if p.name != "plan_deck_height.py":
            others[str(p)] = p.read_text(encoding="utf-8", errors="ignore")
    front = BACKEND.parent / "frontend"
    for d in ("app", "src"):
        for p in (front / d).rglob("*.js*"):
            others[str(p)] = p.read_text(encoding="utf-8", errors="ignore")
    assert not [n for n, s in others.items() if "picked_inches" in s]


def test_no_height_is_stored_and_a_new_floor_to_floor_gives_a_new_wall_height():
    j = job([head("S-203", title(3))], [iv(2, 3)])
    j.answer(j.plan()["asks"][0], "slab:10")
    stored = j.a[dh.floors_doc_id("p")]["floors"][0]
    assert stored["picked_slab_in"] == 10.0
    assert not [k for k in stored if k in ("picked_inches", "height_in", "picked_text", "height_text")], stored
    assert heights(j) == [114.0]
    job([head("S-203", title(3))], [iv(2, 3, 136)], j)
    assert heights(j) in ([None], [126.0]), heights(j)        # asked again, or today's height: never the old 114


def _legacy(j, inches):
    """a row as it was stored before this change: the wall height, the floor to floor, and no thickness"""
    q = j.plan()["asks"][0] if j.plan()["asks"] else j.qs[0]
    T = __import__("datetime")
    old = dh.make_answer("p", "c", q, "o1", user_id="u", name="Ann", role="admin", now=T.datetime(2026, 12, 20, tzinfo=T.timezone.utc))
    old.pop("picked_slab_in", None)
    old.update(picked_inches=inches, picked_text="x", floor_to_floor_in=124.0)
    j.a = {old["_id"]: old}
    return old


def test_an_old_row_that_holds_a_height_gives_up_its_thickness_or_is_asked_again():
    j = job([read("S-203", title(3), 8)], [iv(2, 3)])
    _legacy(j, 116.0)                                         # 124 floor to floor, so an 8" slab
    assert heights(j) == [116.0]
    _legacy(j, 116.03)                                        # not a thickness a person can have chosen
    assert heights(j) == [None] and j.plan()["asks"]


def test_not_sure_leaves_the_stored_thickness_as_it_was():
    j = job([head("S-203", title(3))], [iv(2, 3)])
    j.answer(j.plan()["asks"][0], "slab:10")
    q = job([read("S-203", title(3), 12)], [iv(2, 3)], j).plan()["asks"][0]
    before = dict(j.a[dh.floors_doc_id("p")]["floors"][0])
    j.answer(q, "unsure", name="Bob")
    after = j.a[dh.floors_doc_id("p")]["floors"][0]
    for k in ("picked_slab_in", "evidence", "answered_by_name", "answered_at"):
        assert after[k] == before[k], k
    assert heights(j) == [None]


def _shown_answer(j):
    asks = j.plan()["asks"]
    assert len(asks) == 1
    return dh.person_question(asks[0], j.a)["answer"]


def test_not_sure_after_a_pick_holds_only_for_the_drawings_it_was_said_about():
    """a pick, then Not sure, then new drawings: the floor is a new question, not one already answered Not sure"""
    j = job([head("S-203", title(3))], [iv(2, 3)])
    j.answer(j.plan()["asks"][0], "slab:10")
    q = job([read("S-203", title(3), 12)], [iv(2, 3)], j).plan()["asks"][0]
    j.answer(q, "unsure", name="Bob")
    assert _shown_answer(j) == "not_sure"                      # the same drawings: Bob's Not sure stands
    job([read("S-203", title(3), 14)], [iv(2, 3)], j)
    assert _shown_answer(j) is None and heights(j) == [None]
    assert j.a[dh.floors_doc_id("p")]["floors"][0]["picked_slab_in"] == 10.0      # Ann's pick stays as history


# ── 2: one question, one source picture ────────────────────────────────────────────────────────────────────────

def test_two_unread_sheets_are_two_questions_even_when_their_options_match():
    j = job(TWO, IVS)
    assert [a["floor_keys"] for a in j.plan()["asks"]] == [["FLOOR 2#1"], ["FLOOR 3#1"]]
    for n, q in zip(("S-203", "S-204"), j.plan()["asks"]):
        assert dh.person_question(q, j.a)["pictures"][0]["sheet"] == n
    j.answer(j.plan()["asks"][0], "slab:10")
    assert heights(j) == [114.0, None]


def test_floors_of_one_typical_sheet_share_a_question_that_can_be_taken_apart():
    j = job([head("S-203", "3RD-4TH FLOOR FRAMING PLAN")], IVS)
    asks = j.plan()["asks"]
    assert len(asks) == 1 and asks[0]["floor_keys"] == ["FLOOR 2#1", "FLOOR 3#1"]
    assert dh.person_question(asks[0], j.a)["split"] == {"label": "These floors are different"}
    split(j, asks[0])
    assert [a["floor_keys"] for a in j.plan()["asks"]] == [["FLOOR 2#1"], ["FLOOR 3#1"]] and heights(j) == [None, None]
    assert all(s["split"] is None for s in j.screen())
    j.answer(j.plan()["asks"][0], "slab:8")
    j.answer(j.plan()["asks"][0], "slab:10")
    assert heights(j) == [116.0, 114.0] and not j.plan()["asks"]


def test_floors_read_the_same_share_a_question():
    j = job([read("S-203", title(3), 8), read("S-204", title(4), 8)], IVS)
    assert len(j.plan()["asks"]) == 1
    j = job([read("S-203", title(3), 8), read("S-204", title(4), 10)], IVS)
    assert len(j.plan()["asks"]) == 2


# ── 3: when to ask ─────────────────────────────────────────────────────────────────────────────────────────────

def test_a_general_or_foundation_note_alone_never_makes_a_question():
    for recs in ([head("S-001", "GENERAL NOTES")], [head("S-100", "FOUNDATION PLAN")], []):
        j = job(recs, IVS)
        assert not j.plan()["asks"], (recs and recs[0]["sheet_title"], j.screen())
        assert len(j.built["not_asked"]) >= 2


# ── 4: the rest ────────────────────────────────────────────────────────────────────────────────────────────────

def test_an_entered_value_never_drops_out_and_can_be_kept():
    j = job([read("S-203", title(3), 8)], [iv(2, 3)])
    j.answer(j.plan()["asks"][0], "slab:10")
    job([read("S-203", title(3), 12)], [iv(2, 3)], j)
    assert [o["label"] for o in j.screen()[0]["options"] if o["keep"]] == ['No, keep 10"']
    job([arch(8)], [iv(2, 3)], j)                             # its sheet is gone from the set
    s = j.screen()
    assert len(s) == 1 and 'Ann entered 10"; the slab sheet is no longer in the set' in s[0]["where"] + str(s[0].get("changed")), s
    keep = [o for o in s[0]["options"] if o["keep"]]
    assert [o["label"] for o in keep] == ['Keep 10"'], s[0]["options"]
    j.answer(j.plan()["asks"][0], keep[0]["id"], name="Bob")
    assert heights(j) == [114.0]


def test_no_screen_asks_how_tall_the_walls_are():
    for recs in (TWO, [head("S-203", title(3)), arch(8)], [read("S-203", title(3), 8)]):
        j = job(recs, IVS)
        for s in j.screen():
            assert "How tall" not in s["question"] and "slab" in s["question"], s["question"]
        if j.plan()["asks"]:
            j.answer(j.plan()["asks"][0], "slab:9")
            for q in j.qs:
                assert "How tall" not in dh.person_question(q, j.a)["question"]


def test_an_entered_value_unlike_the_architects_is_listed():
    from lib import plan_disagree as D
    j = job([head("S-203", title(3)), arch(9)], [iv(2, 3)])
    j.answer(j.plan()["asks"][0], "slab:10")
    out = " ".join(str(x) for x in D.slab_findings({"sheet": "A-301", "title": "S", "levels": [], "intervals": [iv(2, 3)], "proof": True},
                                                  dh.slab_facts([head("S-203", title(3)), arch(9)]), j.qs, j.a))
    assert 'Ann entered a 10" slab' in out and 'The architect prints 9"' in out, out


def test_only_a_figure_the_picker_can_send_is_prefilled_and_8_5_8_has_its_own_button():
    j = job([read("S-203", title(3), "8 5/8")], [iv(2, 3)])
    job([read("S-203", title(3), "8 5/8")], [iv(2, 3)], j)
    s = j.screen()[0]
    pre = s["other"]["prefill"]
    assert pre is None or float(pre) * 4 == int(float(pre) * 4), pre
    assert any('8.625"' in o["label"] for o in s["options"]), s["options"]


# ── the property ───────────────────────────────────────────────────────────────────────────────────────────────

def _label_inches(label):
    m = re.search(r'(\d+(?:\.\d+)?)(?: (\d)/(\d))?"', label)
    return float(m.group(1)) + (int(m.group(2)) / int(m.group(3)) if m.group(2) else 0) if m else None


def _draw(R):
    """a drawing set: per floor its own sheet (read or unread), or one typical sheet for all"""
    recs = []
    if R.random() < .25:
        t = "3RD-5TH FLOOR FRAMING PLAN"
        recs.append(head("S-210", t) if R.random() < .6 else read("S-210", t, R.choice((8, 10))))
    else:
        for n in (3, 4, 5):
            x = R.random()
            if x < .4:
                recs.append(head(f"S-20{n}", title(n)))
            elif x < .9:
                recs.append(read(f"S-20{n}", title(n), R.choice((8, 8, 10, 12))))
    if R.random() < .35:
        recs.append(arch(R.choice((8, 9))))
    if R.random() < .15:
        recs.append(head("S-001", "GENERAL NOTES"))
    ivs = [iv(n, n + 1, R.choice((124, 124, 130, 136))) for n in (2, 3, 4)]
    return recs, ivs


def test_property_a_height_is_always_todays_floor_to_floor_less_the_slab_chosen_for_that_floor():
    taps = applied_seen = 0
    for seed in range(1500):
        R = random.Random(seed)
        j, history, chosen = Job(), [_draw(R)], {}
        recs, ivs = history[0]
        job(recs, ivs, j)
        for _step in range(9):
            x = R.random()
            if x < .15:
                recs, ivs = _draw(R)
                history.append((recs, ivs))
                job(recs, ivs, j)
            elif x < .25 and len(history) > 1:                                # undo a redraw
                history.pop()
                recs, ivs = history[-1]
                job(recs, ivs, j)
            elif x < .35:                                                     # only a floor to floor changes
                ivs = [iv(n, n + 1, R.choice((124, 130, 136))) for n in (2, 3, 4)]
                history.append((recs, ivs))
                job(recs, ivs, j)
            else:
                pool = j.plan()["asks"] + [q for q in j.qs if R.random() < .3]
                if not pool:
                    continue
                q = R.choice(pool)
                try:
                    shown = dh.person_question(q, j.a)
                    y = R.random()
                    if y < .08 and shown.get("split"):
                        split(j, q)
                        continue
                    if y < .2:
                        choice = R.choice(("unsure", "not_sure"))
                        value = None
                    elif y < .55 or not shown["options"]:
                        value = R.choice((8, 9, 10, 10.25, 12))
                        choice = f"slab:{value}"
                    else:
                        o = R.choice(shown["options"])
                        choice, value = o["id"], _label_inches(o["label"])
                    n_before = len(j.a.get(dh.floors_doc_id("p"), {}).get("floors", []))
                    j.answer(q, choice, name=R.choice(("Ann", "Bob")))
                except Exception as e:                                        # a refused tap writes nothing
                    assert type(e).__name__ != "AssertionError", (seed, e)
                    continue
                taps += 1
                for k in shown["floor_revs"]:
                    chosen[k] = value
            # THE INVARIANT
            for fq, a in zip(j.qs, j.applied()):
                if a is None:
                    continue
                applied_seen += 1
                k = dh.floor_key(fq)
                f2f = float(fq["floor_to_floor_in"])
                assert chosen.get(k) is not None and abs(height(a) - (f2f - chosen[k])) < .001, (
                    seed, k, height(a), f2f, chosen.get(k), [r["quote"] for r in recs])
            # one question, one source
            for q in j.plan()["asks"]:
                if len(q.get("floor_keys") or []) > 1:
                    sheets = {r["sheet_number"] for r in recs if r["discipline"] == "ST" and r["sheet_title"] != "GENERAL NOTES"}
                    s = dh.person_question(q, j.a)
                    mine = {p["sheet"] for p in s["pictures"] if p.get("structural")} & sheets      # a notes sheet is every floor's
                    typical = sheets == {"S-210"} or (not mine and any(p.get("structural") for p in s["pictures"]))   # the notes sheet only
                    read_same = len({r["quote"] for r in recs if r["sheet_number"] in mine}) == 1
                    assert typical or read_same, (seed, q["floor_keys"], mine, [(r["sheet_number"], r["quote"]) for r in recs])
    assert taps > 2000 and applied_seen > 1000, (taps, applied_seen)
