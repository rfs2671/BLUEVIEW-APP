"""ROY'S RULING (2026-12-22): a slab thickness is ALWAYS confirmed by a person. What the structural plans settle is a PROPOSAL.
Run alone: python -m pytest tests/test_deck_review_1133f.py -q -p no:randomly"""
import asyncio
from datetime import datetime, timezone, timedelta
from fractions import Fraction
from unittest.mock import patch

import pytest

from lib import plan_deck_height as dh
from lib import plan_disagree as pdis
from tests.test_deck_height import rec, LEGEND, IV, _pick_doc

NOW = datetime(2026, 12, 22, tzinfo=timezone.utc)
TYPES = dh.full_height_types(LEGEND)
LEVELS = {"sheet": "A-302.00", "title": "SECTION", "levels": [], "intervals": [
    IV("1ST FLOOR", "2ND FLOOR", 124, "FLOOR_1", "FLOOR_2"),
    IV("2ND FLOOR", "3RD FLOOR", 124, "FLOOR_2", "FLOOR_3"),
    IV("3RD FLOOR", "4TH FLOOR", 124, "FLOOR_3", "FLOOR_4"),
    IV("4TH FLOOR", "5TH FLOOR", 124, "FLOOR_4", "FLOOR_5"),
    IV("5TH FLOOR", "6TH FLOOR", 124, "FLOOR_5", "FLOOR_6")]}


def note(sheet, floor, inches, page):
    return rec(f'SLAB THICKNESS AT FLOOR, U.O.N.: {inches}"', sheet, f"{floor} FLOOR FRAMING PLAN", page=page)


#: floors 2 and 3 print 8" (two sheets), floor 5 prints 10", floor 1 and 4 print nothing
ROWS = [note("S-202.00", "3RD", 8, "s202"), note("S-203.00", "4TH", 8, "s203"), note("S-205.00", "6TH", 10, "s205")]


def built(rows=ROWS):
    return dh.build_questions("P", LEVELS, dh.slab_facts(rows), TYPES)["questions"]


def wall(level):
    return {"item": "Wall type P1A", "wall_type": "P1A", "level": level, "track": "t", "sheet": "A-102", "gross_lf": 100.0, "net_lf": 90.0}


def test_1_a_proposal_reaches_no_takeoff_line_until_a_person_says_yes():
    qs = built()
    proposed = [q for q in qs if dh.resolve(q, {})["state"] == "propose"]
    assert {q["floor"] for q in proposed} >= {"2nd floor", "3rd floor", "5th floor"}
    for q in qs:
        assert dh.applied(q, {}) is None, q["floor"]                      # nothing settles silently, whatever the rows
        assert dh.wall_square_feet([wall(q["level"] + " PLAN")], qs, {}, TYPES) == []
    # the disagreement list never says "Used" without an answer either
    assert not [f for f in pdis.slab_findings(LEVELS, dh.slab_facts(ROWS), qs, {}) if f["sentence"].startswith("Used")]


def test_2_one_confirm_question_per_distinct_thickness_with_every_source():
    qs = built()
    asks = dh.plan_asks("P", qs, {})["asks"]
    conf = [a for a in asks if a.get("proposal")]
    by_floor = {tuple(a["floor_keys"]): a for a in conf}
    assert set(by_floor) == {("FLOOR_2", "FLOOR_3"), ("FLOOR_5",)}, list(by_floor)
    two = by_floor[("FLOOR_2", "FLOOR_3")]
    assert two["proposal_sheets"] == ["S-202.00", "S-203.00"] and two["proposal_slab_in"] == 8.0
    pq = dh.person_question(two, {}, 1, 2)
    assert pq["proposal"] is True and pq["question"].endswith("Correct?") and '8" slab' in pq["question"]
    assert "S-202.00 and S-203.00" in pq["question"] and pq["options"][0]["proposed"] is True
    assert pq["buttons"]["not_sure"].startswith("No")
    assert pq["options"][0]["sheets"] == ["S-202.00", "S-203.00"]          # a picture button for EVERY note the height was read from
    assert len({a["id"] for a in conf}) == len(conf)                       # never the same look twice
    # the ids are stable between two builds of the same drawings
    assert {a["id"] for a in dh.plan_asks("P", built(), {})["asks"] if a.get("proposal")} == {a["id"] for a in conf}


def test_3_yes_applies_the_height_to_every_floor_of_the_group_and_only_those():
    qs = built()
    two = next(a for a in dh.plan_asks("P", qs, {})["asks"] if a.get("proposal") and len(a["floor_keys"]) == 2)
    y = dh.make_answer("P", "c", two, "o1", user_id="u", name="Ann", role="pm", now=NOW)
    ans = {y["_id"]: y}
    got = {q["floor"]: dh.resolve(q, ans)["state"] for q in qs}
    assert got["2nd floor"] == got["3rd floor"] == "confirmed" and got["5th floor"] == "propose"
    assert dh.applied(next(q for q in qs if q["floor"] == "2nd floor"), ans)["picked_inches"] == 116.0
    assert dh.applied(next(q for q in qs if q["floor"] == "5th floor"), ans) is None
    assert [a["floor_keys"] for a in dh.plan_asks("P", qs, ans)["asks"] if a.get("proposal")] == [["FLOOR_5"]]


def test_4_a_no_becomes_the_ordinary_ask_showing_what_the_app_read():
    qs = built()
    two = next(a for a in dh.plan_asks("P", qs, {})["asks"] if a.get("proposal") and len(a["floor_keys"]) == 2)
    n = dh.make_answer("P", "c", two, dh.NOT_SURE, user_id="u", name="Ann", role="pm", now=NOW)
    assert n["rejected_proposal_in"] == 116.0
    ans = {n["_id"]: n}
    assert dh.resolve(next(q for q in qs if q["floor"] == "2nd floor"), ans)["state"] == "ask"
    assert dh.applied(next(q for q in qs if q["floor"] == "2nd floor"), ans) is None
    plan = dh.plan_asks("P", qs, ans)
    assert not [a for a in plan["asks"] if a.get("proposal") and "FLOOR_2" in a["floor_keys"]]
    g = next(a for a in plan["asks"] if "FLOOR_2" in a["floor_keys"])
    assert not g.get("proposal") and g["app_read"] == '8" slab (S-202.00 and S-203.00)'
    pq = dh.person_question(g, ans, 1, 1)
    assert "The app read" in pq["why"] and "not used" in pq["why"] and 'You said 8" was not right.' in pq["where"]
    # then a person's pick settles it, and it stays a pick
    p = dh.make_answer("P", "c", g, "o1", user_id="u", name="Ann", role="pm", now=NOW + timedelta(hours=1))
    both = {**ans, p["_id"]: p}
    assert dh.resolve(next(q for q in qs if q["floor"] == "2nd floor"), both)["state"] in ("picked", "confirmed", "decided")
    assert dh.applied(next(q for q in qs if q["floor"] == "2nd floor"), both) is not None


def test_5_a_no_of_a_changed_proposal_does_not_carry_over():
    qs = built()
    two = next(a for a in dh.plan_asks("P", qs, {})["asks"] if a.get("proposal") and len(a["floor_keys"]) == 2)
    n = dh.make_answer("P", "c", two, dh.NOT_SURE, user_id="u", name="Ann", role="pm", now=NOW)
    other = built([note("S-202.00", "3RD", 7, "s202"), ROWS[1]])
    q2 = next(q for q in other if q["floor"] == "2nd floor")
    assert dh.resolve(q2, {n["_id"]: n})["state"] == "propose"             # the no was about 8", the drawings now say 7"


def test_6_every_stored_answer_carries_an_integer_rev():
    qs = built()
    two = next(a for a in dh.plan_asks("P", qs, {})["asks"] if a.get("proposal"))
    for rev in (1, 2, 5):
        d = dh.make_answer("P", "c", two, "o1", user_id="u", name="Ann", role="pm", now=NOW, rev=rev)
        assert d["rev"] == rev and isinstance(d["rev"], int)
    assert dh.make_answer("P", "c", two, "o1", user_id="u", name="Ann", role="pm", now=NOW)["rev"] == 1


def test_7_the_screen_question_names_the_rev_it_was_read_at():
    qs = built()
    two = next(a for a in dh.plan_asks("P", qs, {})["asks"] if a.get("proposal"))
    assert dh.person_question(two, {}, 1, 1)["rev"] == 0
    d = dh.make_answer("P", "c", two, "o1", user_id="u", name="Ann", role="pm", now=NOW, rev=3)
    assert dh.person_question(two, {d["_id"]: d}, 1, 1)["rev"] == 3


@pytest.mark.parametrize("seed", range(30))
def test_8_shape_space_no_floor_is_ever_applied_without_a_person(seed):
    """Random mixes of floors, sheets and thicknesses (some contradicting): with NO answers nothing is applied, and a yes on exactly
    the confirm question of a floor is the only thing that applies it."""
    import random
    r = random.Random(seed)
    rows = []
    for i, f in enumerate(("3RD", "4TH", "5TH", "6TH")):
        for k in range(r.choice((0, 1, 1, 2))):
            rows.append(note(f"S-{20 + i}{k}.00", f, r.choice((6, 8, 8, 10, 12)), f"p{i}{k}"))
    qs = built(rows)
    assert all(dh.applied(q, {}) is None for q in qs)
    plan = dh.plan_asks("P", qs, {})
    assert plan["settled"] == []
    ans = {}
    for a in plan["asks"]:
        if a.get("proposal"):
            y = dh.make_answer("P", "c", a, "o1", user_id="u", name="Ann", role="pm", now=NOW)
            ans[y["_id"]] = y
            for k in a["floor_keys"]:
                q = next(x for x in qs if dh.floor_key(x) == k)
                assert dh.applied(q, ans)["picked_inches"] == a["options"][0]["inches"]
    assert not [a for a in dh.plan_asks("P", qs, ans)["asks"] if a.get("proposal")]


# ── the routes: the rev stamp ──
def _routes():
    from tests import test_deck_height_routes as R
    return R


def _first_confirm(R, h):
    qs = R.run(h.send("admin", "GET", "deck-height-questions")).json()["questions"]
    return next(q for q in qs if q["proposal"])


def test_9_the_answer_route_stamps_and_checks_the_rev():
    R = _routes()
    h = R.Harness()
    q = _first_confirm(R, h)
    assert q["rev"] == 0
    r1 = R.run(h.again("admin", "POST", f"deck-height-questions/{q['id']}/answer", json={"choice": "o1", "rev": 0}))
    assert r1.status_code == 200 and r1.json()["rev"] == 1
    assert h.db[dh.COLLECTION].docs[0]["rev"] == 1
    # a second person still looking at rev 0 is refused, and nothing is stored
    stale = R.run(h.again("admin", "POST", f"deck-height-questions/{q['id']}/answer", json={"choice": dh.NOT_SURE, "rev": 0}))
    assert stale.status_code == 409 and len(h.db[dh.COLLECTION].docs) == 1 and h.db[dh.COLLECTION].docs[0]["rev"] == 1
    # one who saw rev 1 changes it: rev 2, and the latest answer wins
    ok = R.run(h.again("admin", "POST", f"deck-height-questions/{q['id']}/answer", json={"choice": dh.NOT_SURE, "rev": 1}))
    assert ok.status_code == 200 and ok.json()["rev"] == 2


def test_10_a_no_over_the_route_turns_the_floors_into_the_ordinary_ask():
    R = _routes()
    h = R.Harness()
    q = _first_confirm(R, h)
    r = R.run(h.again("admin", "POST", f"deck-height-questions/{q['id']}/answer", json={"choice": "not_sure"}))
    assert r.status_code == 200
    after = R.run(h.again("admin", "GET", "deck-height-questions")).json()["questions"]
    assert not [x for x in after if x["proposal"] and x["id"] == q["id"]]
    ask = next(x for x in after if "The app read" in x["why"])
    assert 'You said 8" was not right.' in ask["where"] and "The app read" not in ask["where"]


def test_11_the_yes_button_answers_the_question_asked():
    """The title asks about the SLAB, so the buttons name the slab: "Yes, 8" slab". The consequence is one plain line under the title,
    and nothing about wall types or a repeated "what the app read"."""
    qs = built()
    two = next(a for a in dh.plan_asks("P", qs, {})["asks"] if a.get("proposal") and len(a["floor_keys"]) == 2)
    pq = dh.person_question(two, {}, 1, 1)
    assert pq["options"][0]["label"] == 'Yes, 8" slab'
    assert all(o["label"].endswith('" slab') for o in pq["options"])
    assert pq["where"] == 'Then the full-height walls are 9\'-8" (floor to floor 10\'-4"). Nothing is counted until you confirm it.'
    assert pq["types"] == "" and pq["layers"] == "" and all(o["detail"] == "" for o in pq["options"])
    assert "What the app read" not in str(pq)


def test_12_the_first_picture_of_a_proposal_is_a_sheet_it_was_read_from():
    rows = ROWS + [rec('8" THICK ON SITE-POURED CONCRETE SLAB', "A-501.00", "DETAILS", rt="text", page="a501")]
    qs = built(rows)
    two = next(a for a in dh.plan_asks("P", qs, {})["asks"] if a.get("proposal") and len(a["floor_keys"]) == 2)
    o = two["options"][0]
    assert o["sheets"][:2] == ["S-202.00", "S-203.00"] and [str(f["sheet"]) for f in o["facts"]] == o["sheets"]


def _ask_after_no():
    qs = built(ROWS + [rec('8" THICK ON SITE-POURED CONCRETE SLAB', "A-501.00", "DETAILS", rt="text", page="a501"),
                       rec('FLOOR TYPE: REGULAR FLOOR | DESCRIPTION: 8.5" IN-CAST MONOLITHIC SLAB', "A-401.00", "FLOOR ASSEMBLIES", rt="schedule", tier="schedule_cell", page="a401")])
    two = next(a for a in dh.plan_asks("P", qs, {})["asks"] if a.get("proposal") and len(a["floor_keys"]) == 2)
    n = dh.make_answer("P", "c", two, dh.NOT_SURE, user_id="u", name="Ann", role="pm", now=NOW)
    ans = {n["_id"]: n}
    g = next(a for a in dh.plan_asks("P", qs, ans)["asks"] if "FLOOR_2" in a["floor_keys"])
    return dh.person_question(g, ans, 1, 1)


def test_13_the_ask_after_a_no_asks_the_slab_in_two_short_lines():
    pq = _ask_after_no()
    assert pq["slab_ask"] is True and pq["question"].endswith(": how thick is the slab?") and "full-height" not in pq["question"]
    assert pq["where"] == 'The app could not be sure from the drawings. You said 8" was not right.'
    assert len(pq["where"].split(". ")) <= 2 and "The app read" in pq["why"]
    labels = [o["label"] for o in pq["options"]]
    assert all(l.endswith('" slab') for l in labels), labels
    assert all(o["detail"].startswith("Walls would be ") for o in pq["options"])
    assert pq["buttons"]["not_sure"] == "Not sure"


def test_14_the_pictures_are_structural_first_and_the_architect_last():
    pq = _ask_after_no()
    pics = pq["pictures"]
    assert pics and pics[0]["structural"] is True
    flags = [p["structural"] for p in pics]
    assert flags == sorted(flags, reverse=True), pics            # every structural picture before any architect one
    assert "A-401.00" in {p["sheet"] for p in pics if not p["structural"]} and pics[-1]["structural"] is False
    # each address opens the picture it names
    for p in pics:
        assert p["part"] in ("slab", "unread") and isinstance(p["n"], int) and isinstance(p["k"], int)


def test_15_a_note_drawn_as_strokes_is_located_by_the_local_ocr_or_the_plain_zoom_stays():
    from lib import plan_ocr
    from unittest.mock import patch

    class Page:
        width, height = 2000.0, 1000.0

        def render(self, clip, dpi):
            from PIL import Image
            return Image.new("RGB", (1100, 700), (255, 255, 255))
    with patch.object(plan_ocr, "_load", lambda: None):
        assert dh._locate_note(Page(), (0, 0, 400, 300), "SLAB THICKNESS") is None        # no engine: the caller shows the plain zoom

    def engine(_img):
        box = lambda x0, y0, x1, y1: [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
        return [(box(100, 300, 700, 340), "SLAB THICKNESS AT FLOOR, U.O.N.:", 0.99), (box(150, 345, 200, 385), '8"', 0.99),
                (box(100, 40, 400, 80), "SEE PLAN", 0.99)], 0.0
    with patch.object(plan_ocr, "_load", lambda: engine):
        got = dh._locate_note(Page(), (0, 0, 400, 300), "SLAB THICKNESS")
    assert got is not None and got[1] is True
    from PIL import Image
    from io import BytesIO
    h = Image.open(BytesIO(got[0])).height
    assert 150 < h < 400                                                                    # a window round the note, not the whole zoom
    # two heads on the zoom: never guess which one is this note
    def two(_img):
        box = lambda x0, y0, x1, y1: [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
        return [(box(100, 300, 700, 340), "SLAB THICKNESS AT FLOOR", 0.9), (box(100, 500, 700, 540), "SLAB THICKNESS AT ROOF", 0.9)], 0.0
    with patch.object(plan_ocr, "_load", lambda: two):
        assert dh._locate_note(Page(), (0, 0, 400, 300), "SLAB THICKNESS") is None
