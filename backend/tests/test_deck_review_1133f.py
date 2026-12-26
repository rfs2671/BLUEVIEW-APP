"""ROY'S RULING (2026-12-22): a slab thickness is ALWAYS confirmed by a person. What the structural plans settle is a PROPOSAL.
Run alone: python -m pytest tests/test_deck_review_1133f.py -q -p no:randomly"""
import asyncio
import os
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
    assert set(by_floor) == {("2ND FLOOR#1", "3RD FLOOR#1"), ("5TH FLOOR#1",)}, list(by_floor)
    two = by_floor[("2ND FLOOR#1", "3RD FLOOR#1")]
    assert two["proposal_sheets"] == ["S-202.00", "S-203.00"] and two["proposal_slab_in"] == 8.0
    pq = dh.person_question(two, {}, 1, 2)
    assert pq["proposal"] is True and pq["question"].endswith("Correct?") and '8" slab' in pq["question"]
    assert "S-202.00 and S-203.00" in pq["question"] and pq["options"][0]["proposed"] is True
    assert pq["buttons"] == {"no": "No, that is not right", "not_sure": "Not sure"}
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
    assert dh.applied(next(q for q in qs if q["floor"] == "2nd floor"), ans)["height_in"] == 116.0
    assert dh.applied(next(q for q in qs if q["floor"] == "5th floor"), ans) is None
    assert [a["floor_keys"] for a in dh.plan_asks("P", qs, ans)["asks"] if a.get("proposal")] == [["5TH FLOOR#1"]]


def test_4_a_no_becomes_the_ordinary_ask_showing_what_the_app_read():
    qs = built()
    two = next(a for a in dh.plan_asks("P", qs, {})["asks"] if a.get("proposal") and len(a["floor_keys"]) == 2)
    n = dh.make_answer("P", "c", two, dh.NOT_SURE, user_id="u", name="Ann", role="pm", now=NOW)
    assert n["rejected_slab_in"] == 8.0
    ans = {n["_id"]: n}
    assert dh.resolve(next(q for q in qs if q["floor"] == "2nd floor"), ans)["state"] == "ask"
    assert dh.applied(next(q for q in qs if q["floor"] == "2nd floor"), ans) is None
    plan = dh.plan_asks("P", qs, ans)
    assert not [a for a in plan["asks"] if a.get("proposal") and "2ND FLOOR#1" in a["floor_keys"]]
    g = next(a for a in plan["asks"] if "2ND FLOOR#1" in a["floor_keys"])
    assert not g.get("proposal") and g["app_read"] == '8" slab (S-202.00 and S-203.00)'
    pq = dh.person_question(g, ans, 1, 1)
    assert "The app read" in pq["why"] and "not used" in pq["why"]
    assert pq["changed"] == 'Ann did not confirm 8".' and "confirm" not in pq["where"]        # a row of this kind cannot tell a No from a Not sure: words true of both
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
    pq = dh.person_question(two, {}, 1, 1)
    assert set(pq["floor_revs"].values()) == {0} and pq["evidence"]
    doc, _ = dh.write_answer("P", "c", None, qs, {}, "o1", question_id=two["id"], evidence=pq["evidence"], floor_revs=pq["floor_revs"],
                             user_id="u", name="Ann", role="pm", now=NOW)
    assert set(dh.person_question(two, {doc["_id"]: doc}, 1, 1)["floor_revs"].values()) == {1}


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
                assert dh.applied(q, ans)["height_in"] == a["options"][0]["inches"]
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
    assert set(q["floor_revs"].values()) == {0}
    url = f"deck-height-questions/{q['id']}/answer"
    echo = {"evidence": q["evidence"], "floor_revs": q["floor_revs"]}
    r1 = R.run(h.again("admin", "POST", url, json=dict(echo, choice="o1")))
    assert r1.status_code == 200 and set(r1.json()["floor_revs"].values()) == {1}
    assert h.db[dh.COLLECTION].docs[0]["rev"] == 1
    # a second person still looking at rev 0 is refused, and nothing is stored
    stale = R.run(h.again("pm_full", "POST", url, json=dict(echo, choice=dh.NOT_SURE)))
    assert stale.status_code == 409 and stale.json()["code"] == "answered_by_other" and h.db[dh.COLLECTION].docs[0]["rev"] == 1
    # one who saw rev 1 changes it: rev 2, and the latest answer wins
    ok = R.run(h.again("admin", "POST", url, json={"choice": dh.NOT_SURE, "evidence": q["evidence"], "floor_revs": r1.json()["floor_revs"]}))
    assert ok.status_code == 200 and set(ok.json()["floor_revs"].values()) == {2}


def test_10_a_no_over_the_route_turns_the_floors_into_the_ordinary_ask():
    R = _routes()
    h = R.Harness()
    q = _first_confirm(R, h)
    r = R.run(h.again("admin", "POST", f"deck-height-questions/{q['id']}/answer", json={"choice": "not_sure"}))
    assert r.status_code == 200
    after = R.run(h.again("admin", "GET", "deck-height-questions")).json()["questions"]
    assert not [x for x in after if x["proposal"] and x["id"] == q["id"]]
    ask = next(x for x in after if "The app read" in x["why"])
    assert ask["changed"] == 'Admin said 8" was not right.' and "You" not in ask["where"] and "The app read" not in ask["where"]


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
    g = next(a for a in dh.plan_asks("P", qs, ans)["asks"] if "2ND FLOOR#1" in a["floor_keys"])
    return dh.person_question(g, ans, 1, 1)


def test_13_the_ask_after_a_no_asks_the_slab_in_two_short_lines():
    pq = _ask_after_no()
    assert pq["slab_ask"] is True and pq["question"].endswith((": how thick is the slab over it?", ": how thick is the slab over each?")) and "full-height" not in pq["question"]
    # ruled 2026-12-22: the reason is said in the drawings' own terms, sheet by sheet
    assert pq["where"] == ('S-202.00 and S-203.00 print 8". The architect\'s A-401.00 prints 8.5".') and pq["changed"] == 'Ann did not confirm 8".'
    assert "The app read" in pq["why"]
    labels = [o["label"] for o in pq["options"]]
    assert labels == ['8" slab', '8.5" slab'], labels
    assert [o["detail"].split(" Walls would be ")[0] for o in pq["options"]] == ["S-202.00 and S-203.00.", "Architect's A-401.00."]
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


def test_16_the_button_text_is_only_the_height_and_how_it_was_read_is_behind_the_tap():
    rows = [dict(r, tier="vision_read", source="vision") if r["sheet_number"] == "S-202.00" else r for r in ROWS] + [
        rec('FLOOR TYPE: REGULAR FLOOR | DESCRIPTION: 8.5" IN-CAST MONOLITHIC SLAB', "A-401.00", "FLOOR ASSEMBLIES", rt="schedule", tier="schedule_cell", page="a401")]
    qs = built(rows)
    asks = [a for a in dh.plan_asks("P", qs, {})["asks"] if len(a["options"]) >= 2 and not a.get("proposal")]
    assert asks
    for a in asks:
        pq = dh.person_question(a, {}, 1, 1)
        for o in pq["options"]:
            assert ". Walls would be " in o["detail"] and o["detail"].endswith('".') and '"' not in o["detail"].split(". Walls")[0], o["detail"]
        assert "text layer" not in str(pq) and "text layer" not in pq["where"]
    pq = dh.person_question(next(a for a in asks if any("2ND FLOOR" in k for k in a["floor_keys"])), {}, 1, 1)
    assert "from a picture of the sheet" in pq["why"] and "S-202.00" in pq["why"]


# ── the OCR locate is bounded: a child process, cached per sheet, capped wait, slab pictures only ──
def _run(c):
    return asyncio.run(c)


def _upserting(db, name):
    """The shared fake ignores upsert=True (Mongo does not): give the collection Mongo's behaviour for the one write the module makes."""
    col = db[name]
    plain = col.update_one

    async def upserting(flt, update, upsert=False, **kw):
        r = await plain(flt, update, **kw)
        if r.matched_count == 0 and upsert:
            col.docs.append({**{k: v for k, v in flt.items() if not k.startswith("$")}, **update.get("$set", {})})
        return r
    col.update_one = upserting
    return db


def test_17_a_sheet_is_located_once_and_the_answer_is_kept():
    from lib import plan_note_locate as pnl
    from tests.async_fake_mongo import AsyncFakeDB
    db = _upserting(AsyncFakeDB(), "plan_note_boxes")
    calls = []

    async def child(pdf, page, clip, needle):
        calls.append((pdf, page))
        return {"box": [1, 2, 3, 4], "lh": 5.0}

    async def go():
        with patch.object(pnl, "_child", child):
            a = await pnl.locate(db, "x.pdf", "h1", 6, (0, 0, 10, 10), "SLAB THICKNESS")
            b = await pnl.locate(db, "x.pdf", "h1", 6, (0, 0, 10, 10), "SLAB THICKNESS")
            c = await pnl.locate(db, "x.pdf", "h2", 6, (0, 0, 10, 10), "SLAB THICKNESS")        # another file: its own key
        return a, b, c
    a, b, c = _run(go())
    assert a == b == {"box": [1, 2, 3, 4], "lh": 5.0} and len(calls) == 2


def test_17b_two_notes_with_the_same_words_on_one_sheet_each_get_their_own_box():
    from lib import plan_note_locate as pnl
    from tests.async_fake_mongo import AsyncFakeDB
    db = _upserting(AsyncFakeDB(), "plan_note_boxes")

    async def child(pdf, page, clip, needle):
        return {"box": [float(v) for v in clip], "lh": 5.0}

    async def go():
        with patch.object(pnl, "_child", child):
            one = await pnl.locate(db, "x.pdf", "h1", 6, (0, 0, 10, 10), "SLAB THICKNESS")
            two = await pnl.locate(db, "x.pdf", "h1", 6, (50, 0, 60, 10), "SLAB THICKNESS")
        return one, two
    one, two = _run(go())
    assert one["box"] == [0.0, 0.0, 10.0, 10.0] and two["box"] == [50.0, 0.0, 60.0, 10.0]


def test_18_a_slow_locate_is_capped_and_the_next_open_finds_it_stored():
    from lib import plan_note_locate as pnl
    from tests.async_fake_mongo import AsyncFakeDB
    db = _upserting(AsyncFakeDB(), "plan_note_boxes")

    async def slow(pdf, page, clip, needle):
        await asyncio.sleep(0.4)
        return {"box": [1, 2, 3, 4], "lh": 5.0}

    async def go():
        with patch.object(pnl, "_child", slow), patch.object(pnl, "WAIT_S", 0.05):
            first = await pnl.locate(db, "x.pdf", "h", 6, (0, 0, 10, 10), "SLAB THICKNESS")     # waited 0.05 s: None (the plain zoom)
            await asyncio.sleep(0.6)                                                             # the child carried on and stored it
            second = await pnl.locate(db, "x.pdf", "h", 6, (0, 0, 10, 10), "SLAB THICKNESS")
        return first, second
    first, second = _run(go())
    assert first is None and second == {"box": [1, 2, 3, 4], "lh": 5.0}


def test_19_flag_on_the_crop_route_never_runs_the_ocr_in_the_web_process_and_only_a_slab_picture_asks(monkeypatch):
    monkeypatch.setenv("PLAN_NOTE_LOCATE", "1")
    _t19()


def _t19():
    """The route renders the plain zoom, asks the child process for the box, and draws it; a wall picture never asks."""
    from lib import plan_ocr
    R = _routes()
    h = R.Harness()
    q = _first_confirm(R, h)
    asked = []

    async def fake_locate(db, path, fh, pg, clip, needle):
        asked.append(needle)
        return None
    from io import BytesIO
    from PIL import Image
    b = BytesIO()
    Image.new("RGB", (30, 20), (250, 204, 21)).save(b, "PNG")

    def fake_render(page, needle, wall, context=(), **kw):
        if not wall and kw.get("region") is not None or not wall:
            kw["need"].append((0, 0, 1, 1)) if kw.get("need") is not None else None
        return b.getvalue(), not wall

    class Pg:
        def close(self):
            pass

    async def items(_pid):
        return [], {}, {}

    async def pdf(*a, **k):
        return "unused.pdf"
    from lib import plan_note_locate as pnl
    server = R.server

    def boom():
        raise AssertionError("the OCR engine must not be loaded in the web process")
    with patch.object(server, "_spot_current_items", items), patch.object(server, "_spot_pdf", pdf), \
            patch("lib.plan_page.open_page", lambda *a, **k: Pg()), patch.object(dh, "render_crop_info", fake_render), \
            patch.object(pnl, "locate", fake_locate), patch.object(plan_ocr, "_load", boom):
        r = R.run(h.again("admin", "GET", f"deck-height-questions/{q['id']}/crop?part=slab&n=0&k=0"))
        assert r.status_code == 200 and asked == ["SLAB THICKNESS"] or r.status_code == 200 and len(asked) == 1
        n = len(asked)
        r2 = R.run(h.again("admin", "GET", f"deck-height-questions/{q['id']}/crop?part=wall"))
        assert len(asked) == n                                                   # the wall drawing never asks for a located note


class _FakePage:
    """A page whose text layer has no words for the note (it is drawn as strokes): 30 small words elsewhere, so a text row is 10 pt."""
    width, height = 3000.0, 2000.0

    def __init__(self):
        self.directed_word_boxes = [("W%d" % i, 10.0 * i, 5.0, 10.0 * i + 8, 15.0) for i in range(30)]
        self.rendered = []

    def render(self, clip, dpi):
        from PIL import Image
        self.rendered.append(tuple(clip))
        return Image.new("RGB", (max(1, int((clip[2] - clip[0]) * dpi / 72)), max(1, int((clip[3] - clip[1]) * dpi / 72))), (255, 255, 255))


def _yellow(png):
    from io import BytesIO
    from PIL import Image
    im = Image.open(BytesIO(png)).convert("RGB")
    return any(p == (250, 204, 21) for p in im.getdata())


def test_20_flag_off_a_short_region_is_padded_a_row_and_boxed_a_tall_one_is_plain(monkeypatch):
    monkeypatch.delenv("PLAN_NOTE_LOCATE", raising=False)
    pg = _FakePage()
    png, boxed = dh.render_crop_info(pg, "SLAB THICKNESS", False, [], region=(100.0, 500.0, 400.0, 528.0))   # 28 pt = under 3 rows of 10 pt
    assert boxed and _yellow(png)
    assert pg.rendered[-1][1] == 490.0 and pg.rendered[-1][3] == 538.0                                       # one 10 pt row above and below
    pg2 = _FakePage()
    png2, boxed2 = dh.render_crop_info(pg2, "SLAB THICKNESS", False, [], region=(100.0, 500.0, 400.0, 800.0))   # a 300 pt zone: never a guessed box
    assert not boxed2 and not _yellow(png2)
    assert pg2.rendered[-1][1] == 490.0 and pg2.rendered[-1][3] == 810.0


def test_21_flag_off_there_is_no_subprocess_and_no_ocr_import(monkeypatch):
    """Run the route's crop in a clean interpreter with the flag off: lib.plan_ocr / rapidocr / lib.plan_note_locate are never imported and
    no subprocess is started."""
    import subprocess, sys, textwrap
    code = textwrap.dedent("""
        import os, sys, subprocess
        os.environ.pop("PLAN_NOTE_LOCATE", None)
        calls = []
        real = subprocess.Popen
        class P(real):
            def __init__(self, *a, **k):
                calls.append(a); super().__init__(*a, **k)
        subprocess.Popen = P
        import asyncio
        asyncio.create_subprocess_exec = lambda *a, **k: calls.append(a)
        from lib import plan_deck_height as dh
        class Pg:
            width, height = 3000.0, 2000.0
            directed_word_boxes = []
            def render(self, clip, dpi):
                from PIL import Image
                return Image.new("RGB", (50, 50))
        need = None
        dh.render_crop_info(Pg(), "SLAB THICKNESS", False, [], region=(1.0, 500.0, 400.0, 528.0), need=need)
        bad = [m for m in sys.modules if m in ("lib.plan_ocr", "lib.plan_note_locate", "rapidocr_onnxruntime", "onnxruntime")]
        assert not bad, bad
        assert not calls, calls
        print("CLEAN")
    """)
    r = subprocess.run([sys.executable, "-I", "-c", "import sys; sys.path.insert(0, %r); exec(%r)" % (os.getcwd(), code)],
                       capture_output=True, text=True, cwd=os.getcwd(), timeout=120)
    assert "CLEAN" in r.stdout, r.stderr[-800:] + r.stdout[-300:]


def test_22_flag_off_the_route_never_imports_the_locator(monkeypatch):
    src = open(os.path.join(os.path.dirname(os.path.dirname(__file__)), "server.py"), encoding="utf-8").read()
    i = src.index('_locate_on = os.environ.get("PLAN_NOTE_LOCATE"')
    seg = src[i:i + 3000]
    assert "from lib import plan_note_locate" in seg and seg.index("if _locate_on and need") < seg.index("from lib import plan_note_locate")
    assert "if _locate_on and need" in seg
