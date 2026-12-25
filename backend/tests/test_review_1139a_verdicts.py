"""The review of 9bf110d5, reproduced as tests (synthetic drawings only).

  1  "none of them is a tag" must never be stored as "they are all tags": every button carries its own verdict, the post
     echoes the question as shown, and the server derives nothing from the words or from the group's state.
  2  "is every tag on this floor circled?" is skipped only when the sheet reconciles.
  3  a floor whose right answer is 0 finishes: a confirmed 0 where the sheet reconciles, else "not found" by name.
  4  an empty outline drawn as separate strokes is seen.
  5  "w1", "(W1)", "W1*" are places of W1: asked, never counted by themselves, never dropped.
  and: a place belongs to exactly one open question; what depends on a set-aside question waits for it; and, over random
  pages with a truthful person, the count is right or the floor is named - never a wrong confirmed number."""
from __future__ import annotations

import asyncio
import os as _os
import random
import sys as _sys
from datetime import datetime, timezone
from unittest.mock import patch

import pytest

_HERE = _os.path.dirname(_os.path.abspath(__file__))
_sys.path[:0] = [_HERE, _os.path.dirname(_HERE)]
for _k, _v in (("APP_BASE_URL", "x"), ("MONGO_URL", "mongodb://localhost:1"), ("DB_NAME", "x"), ("JWT_SECRET", "x"),
               ("QWEN_API_KEY", "x")):
    _os.environ.setdefault(_k, _v)

from fastapi import HTTPException  # noqa: E402

import server  # noqa: E402
import test_a_person_confirms_what_the_drawing_read_cannot_settle as T  # noqa: E402
from lib import plan_openings as op, plan_page, plan_spot_questions as Q, plan_tag_symbols as pts  # noqa: E402
from test_review_1136c_schedule_regions import hexagon, word  # noqa: E402
from test_review_1136e_layered_census import page  # noqa: E402

NOW = datetime(2026, 12, 22, tzinfo=timezone.utc)
WHO = dict(user_id="u", name="Maria", role="pm", now=NOW)
NO_OCR = {"symbols": [], "unread": [], "other": []}


def hx(cx, cy, layer=""):
    return dict(hexagon(cx, cy, 24, 16), layer=layer)


def dia(cx, cy, layer="A-WALL-TAGS"):
    p = [(cx, cy - 11), (cx + 11, cy), (cx, cy + 11), (cx - 11, cy)]
    return {"layer": layer, "rect": (cx - 11, cy - 11, cx + 11, cy + 11), "colour": (0, 0, 0), "width": 0.5,
            "items": [("l", p[i], p[(i + 1) % 4]) for i in range(4)]}


def strokes(d, rng=None):
    """the same outline as one path per side, in any order and direction, one side drawn twice"""
    rng = rng or random.Random(1)
    out = []
    items = list(d["items"])
    items.append(items[0])
    rng.shuffle(items)
    for it in items:
        a, b = (it[1], it[2]) if rng.random() < 0.5 else (it[2], it[1])
        out.append({"layer": d["layer"], "colour": (0, 0, 0), "width": 0.5, "items": [("l", a, b)],
                    "rect": (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))})
    return out


def w(t, cx, cy):
    return word(t, cx - 6, cy - 3, cx + 6, cy + 3)


FAMS = {"WINDOW SCHEDULE": {"tags": ["W1"], "kind": "window", "shapes": {"W1": "hexagon"},
                            "outlines": {"W1": op.outline_geometry(hx(100, 100))}}}


def read_page(words, drawings):
    """the pipeline's own read of a synthetic page -> (the question group or None, the live read)"""
    pg = page(words, drawings)
    pg.close = lambda: None
    with patch.object(plan_page, "open_page", lambda p, n: pg), patch.object(op, "ocr_symbols_of", lambda a, b: NO_OCR):
        live = server._spot_read_page("x", 1, ["W1"], FAMS)["W1"]
    n, m = len(live["read"]), len(live["read"]) + len(live["unseated"])
    if m == n:
        return None, live
    item = {"track": "filed", "sheet": "A-101.00", "subject": "W1", "kind": "tag_count_refused",
            "detail": f"W1 on A-101.00: not counted - ({n} tag symbol(s) read, {m} printed outside tables;"}
    g = Q.build_group("p", item, {"file_id": "f", "file_hash": "h", "page_number": 1, "sheet_title": "FIRST FLOOR PLAN",
                                  "sheet_number": "A-101.00"}, "WINDOW SCHEDULE", live, now=NOW)
    return g, live


def questions(groups):
    return Q.questions_for(Q.rank(groups, {}, batch=Q.BATCH_ASK_ONCE)["ordered"])


def open_questions(groups):
    return [q for q in questions(groups) if q.get("answer") is None]


def places_of(q):
    if q["kind"] in ("spot_group", "complete_group"):
        return [(m["group_id"], m["spot_id"]) for m in q["members"]]
    return [(q["group_id"], q["spot_id"])]


def assert_one_question_per_place(groups):
    seen = [p for q in open_questions(groups) for p in places_of(q) if p[1] != Q.COMPLETE]
    assert len(seen) == len(set(seen)), "a place is in two open questions"
    want = {(g["_id"], s["id"]) for g in groups if g["status"] == Q.READY for s in g["spots"]
            if s.get("answer") is None}
    assert set(seen) == want, "a place with no answer is in no question"


async def _noop(*a, **k):
    return None


def route(db, fn, *args):
    with patch.object(server, "db", db), patch.object(server, "audit_log", _noop), \
            patch.object(server, "_spot_blockers", T._no_blockers):
        return asyncio.run(fn(*args, current_user=T.MARIA))


def listed(db):
    return route(db, server.list_spot_questions, T.PID)["questions"]


def press(db, q, button):
    """what the screen posts when one button of a question is pressed"""
    verdict = q["verdicts"][button]
    if q["kind"] in ("spot_group", "complete_group"):
        members = [{"group_id": m["group_id"], "spot_id": m["spot_id"], "seen": m["seen"], "verdict": verdict}
                   for m in q["members"]]
        return route(db, server.answer_spot_questions_many, T.PID,
                     server.SpotAnswerMany(shown=q["shown"], members=members))
    return route(db, server.answer_spot_question, T.PID, q["group_id"], q["spot_id"],
                 server.SpotAnswer(verdict=verdict, shown=q["shown"], seen=q["seen"]))


def stored(db, gid):
    return next(d for d in db[Q.COLLECTION].docs if d["_id"] == gid)


def aside_group(reason, lv=2, tag="D36", reconciled=False):
    g = T._groups(only={(lv, tag)})[0]
    spots = [dict(s, aside={"reason": reason, "shape": "rect", "layer": "A-WALL-TAGS"}) for s in g["spots"]]
    return dict(g, spots=spots, outlines_reconciled=reconciled)


# ── 1: what a button says is what is stored ──────────────────────────────────

@pytest.mark.parametrize("reason,words", [("other_kind", "wall-type marks"), ("other_shape", "door tags?")])
def test_none_of_them_is_stored_as_not_a_tag_through_the_route_for_both_wordings(reason, words):
    g = aside_group(reason)
    db, _ = T._evidence(groups=[g])
    q = listed(db)[0]
    assert words in q["question"] and q["verdicts"]["yes" if reason == "other_kind" else "yes"] == "not_a_tag"
    press(db, q, "yes")
    now = stored(db, g["_id"])
    assert {(s["answer"], s["verdict"]) for s in now["spots"]} == {("no", "not_a_tag")}


def test_a_question_that_changed_under_an_open_screen_is_409_and_nothing_is_written():
    g = aside_group("other_kind")
    db, _ = T._evidence(groups=[g])
    q = listed(db)[0]
    doc = stored(db, g["_id"])
    doc["spots"] = [{k: v for k, v in s.items() if k != "aside"} for s in doc["spots"]]     # a rebuild: no longer set aside
    with pytest.raises(HTTPException) as e:
        press(db, q, "yes")
    assert e.value.status_code == 409
    assert all(s["answer"] is None and "verdict" not in s for s in stored(db, g["_id"])["spots"])


def test_a_rebuild_that_keeps_the_question_keeps_the_screen_good():
    g = aside_group("other_kind")
    db, _ = T._evidence(groups=[g])
    q = listed(db)[0]
    stored(db, g["_id"]).update(refusal_detail=g["refusal_detail"] + " ", updated_at=NOW)
    press(db, q, "yes")
    assert {s["answer"] for s in stored(db, g["_id"])["spots"]} == {"no"}


def test_an_old_screen_that_sends_no_verdict_is_told_to_reload_and_nothing_is_written():
    g = aside_group("other_kind")
    db, _ = T._evidence(groups=[g])
    sid = g["spots"][0]["id"]
    with pytest.raises(HTTPException) as e:
        route(db, server.answer_spot_question, T.PID, g["_id"], sid, server.SpotAnswer(seen=""))
    assert e.value.status_code == 409 and "Reload" in e.value.detail
    assert all(s["answer"] is None for s in stored(db, g["_id"])["spots"])


def test_an_earlier_stored_answer_reads_by_its_place_answer_alone():
    """Stored before verdicts existed: yes = a tag, no = not a tag. The row is read as it is and never rewritten."""
    g = T._groups(only={(2, "D36")})[0]
    g = dict(g, spots=[dict(s, answer="yes" if i < 2 else "no") for i, s in enumerate(g["spots"])],
             completeness={"answer": "yes"})
    assert Q.confirmed_count(g) == len(g["read_symbols"]) + 2


# ── 2 and 3: the floor question and a floor whose answer is 0 ────────────────

def test_the_floor_is_still_asked_when_every_doubtful_place_is_excused_and_the_sheet_does_not_reconcile():
    ws = [w("W1", c, 100) for c in (200, 400, 600)] + [w("W1", 300, 400)]
    dr = [hx(c, 100) for c in (200, 400, 600)] + [dia(300, 400), hx(800, 400)]      # one tag drawn with no text
    g, _ = read_page(ws, dr)
    for s in g["spots"]:
        g = Q.answer_spot(g, s["id"], Q.NO, **WHO)
    assert not g["outlines_reconciled"] and Q.needs_completeness(g) and Q.confirmed_count(g) is None
    assert [q["spot_id"] for q in open_questions([g])] == [Q.COMPLETE]


@pytest.mark.parametrize("reconciled", [True, False])
def test_a_floor_with_nothing_left_finishes_as_a_confirmed_0_only_where_the_sheet_reconciles(reconciled):
    groups = []
    for lv in (3, 4):
        g = dict(T._groups(only={(lv, "G2")})[0], outlines_reconciled=reconciled)
        for s in g["spots"]:
            g = Q.answer_spot(g, s["id"], Q.NO, user_id=T.MARIA["id"], name=T.MARIA["full_name"], role="pm", now=NOW)
        assert Q.state(g) == "complete" and Q.confirmed_count(g) == (0 if reconciled else None)
        assert not open_questions([g])
        groups.append(g)
    t = T.TX.build(T._records(groups=groups), [], {})
    zeros = [ln for ln in T._dw(t.lines) if ln.tag.endswith("G2") and ln.scope == "Floor" and ln.qty == 0]
    total = T._line(t.lines, "G2", "Building")
    assert total is not None, "the building total is not blocked"
    assert total.qty == 1
    if reconciled:
        assert len(zeros) == 2 and all("checked by Maria Lopez" in ln.check for ln in zeros)
        assert "was found on floor 2." in total.check and "A person checked" not in total.check, total.check
    else:
        assert not zeros
        # floor 2 was read and has none; 3 and 4 were looked at and excused, but nothing proves no tag is drawn there
        assert "no G2 door tag was found on floors 2 to 4." in total.check, total.check
        assert "where it is printed on floors 3, 4: none is a tag" in total.check
    plain = __import__("lib.plan_takeoff_plain", fromlist=["x"])
    said = str(plain.plain(t, t.height))
    assert ("checked by Maria Lopez" if reconciled else "no G2 door tag was found on floors 2 to 4") in said
    wb = __import__("openpyxl").load_workbook(__import__("io").BytesIO(T.TX.write(t, project_name="x", generated="y")))
    cells = " ".join(str(c) for ws_ in wb for r in ws_.iter_rows(values_only=True) for c in r if c)
    assert ("checked by Maria Lopez" if reconciled else "no G2 door tag was found on floors 2 to 4") in cells
    assert not [c for c in [cells] if __import__("re").search(r"[a-z0-9]\.\.(?!\.)", c)], "a sentence ends in one full stop"


# ── 4: an outline drawn as separate strokes ──────────────────────────────────

@pytest.mark.parametrize("seed", range(12))
def test_an_empty_outline_drawn_stroke_by_stroke_means_not_reconciled(seed):
    tl = "X|A-DOOR-IDEN"
    ws = [w("W1", c, 100) for c in (200, 400, 600)]
    dr = [hx(c, 100, tl) for c in (200, 400, 600)]
    row = op.floor_records(page(ws, dr), FAMS, None, "x")["census"]["W1"]
    assert row["reconciled"] is True
    rng = random.Random(seed)
    row = op.floor_records(page(ws, dr + strokes(hx(800, 400, tl), rng)), FAMS, None, "x")["census"]["W1"]
    assert row["reconciled"] is False
    broken = strokes(hx(800, 400, tl), rng)
    lost = broken[0]["items"][0]
    broken = [d for d in broken if {d["items"][0][1], d["items"][0][2]} != {lost[1], lost[2]}]
    row = op.floor_records(page(ws, dr + broken), FAMS, None, "x")["census"]["W1"]
    assert row["reconciled"] is False, "a stroke cluster of a tag's size that cannot be joined"


def test_a_leader_line_on_the_tag_layer_is_not_a_tag():
    tl = "X|A-DOOR-IDEN"
    ws = [w("W1", c, 100) for c in (200, 400, 600)]
    dr = [hx(c, 100, tl) for c in (200, 400, 600)]
    dr.append({"layer": tl, "rect": (212, 100, 236, 118), "items": [("l", (212, 100), (236, 118))], "colour": (0, 0, 0)})
    assert op.floor_records(page(ws, dr), FAMS, None, "x")["census"]["W1"]["reconciled"] is True


# ── 5: odd spellings are places ──────────────────────────────────────────────

@pytest.mark.parametrize("spelt", ["w1", "W1.", "(W1)", "W1*", "[w1]", "W1,"])
def test_a_mark_spelt_oddly_is_asked_never_counted_and_never_dropped(spelt):
    ws = [w("W1", c, 100) for c in (200, 400, 600)] + [w(spelt, 800, 100)]
    dr = [hx(c, 100) for c in (200, 400, 600)]
    g, live = read_page(ws, dr)
    assert g is not None and len(live["read"]) == 3 and len(g["spots"]) == 1
    with patch.object(op, "ocr_symbols_of", lambda a, b: NO_OCR):
        got = op.floor_records(page(ws, dr), FAMS, None, "x")
    assert got["count_refused"][0]["printed_unseated"] == 1


# ── one place, one question; dependants wait ─────────────────────────────────

@pytest.mark.parametrize("reconciled", [True, False])
def test_while_the_set_aside_question_is_open_nothing_that_depends_on_it_is_asked(reconciled):
    g = aside_group("other_shape", reconciled=reconciled)
    db, _ = T._evidence(groups=[g])
    qs = listed(db)
    assert [q["kind"] for q in qs] == ["spot_group"], [q["question"] for q in qs]
    assert_one_question_per_place([g])
    press(db, qs[0], "yes")                                   # none of them is a tag
    left = [q for q in listed(db) if q.get("answer") is None]
    assert [q["spot_id"] for q in left] == ([] if reconciled else [Q.COMPLETE])


@pytest.mark.parametrize("reconciled", [True, False])
def test_after_some_are_only_what_is_still_open_is_shown(reconciled):
    g = aside_group("other_shape", reconciled=reconciled)
    db, _ = T._evidence(groups=[g])
    q = listed(db)[0]
    assert q["verdicts"]["no"] == Q.V_ONE_BY_ONE
    n = len(q["singles"])
    press(db, q["singles"][0], "yes")
    left = [x for x in listed(db) if x.get("answer") is None]
    assert sum(len(places_of(x)) for x in left if x["spot_id"] != Q.COMPLETE) == n - 1
    assert_one_question_per_place([stored(db, g["_id"])])
    for x in list(left):
        if x["kind"] == "spot_group":
            press(db, x, "yes")
        elif x["spot_id"] != Q.COMPLETE:
            press(db, x, "no")
    left = [x for x in listed(db) if x.get("answer") is None]
    assert [x["spot_id"] for x in left] == ([] if reconciled else [Q.COMPLETE])


# ── random pages, a truthful person ──────────────────────────────────────────

def make_page(rng):
    """(words, drawings, truth): truth is where a W1 window tag is DRAWN, textless ones included. It is the generator's
    own list: nothing here asks the product what a tag is."""
    words, drawings, truth = [], [], []
    slots = [(150 + 110 * i, 120 + 130 * j) for i in range(8) for j in range(4)]
    rng.shuffle(slots)
    tl = "X|A-DOOR-IDEN"

    def draw(d):
        drawings.extend(strokes(d, rng) if rng.random() < 0.15 else [d])
    real = rng.randrange(0, 5)
    for _ in range(real):
        cx, cy = slots.pop()
        words.append(w("W1", cx, cy))
        draw(hx(cx, cy, tl))
        truth.append((cx, cy))
    for _ in range(rng.randrange(0, 3)):                     # a real tag, its mark spelt oddly
        cx, cy = slots.pop()
        words.append(w(rng.choice(["w1", "W1.", "(W1)", "W1*"]), cx, cy))
        drawings.append(hx(cx, cy, tl))
        truth.append((cx, cy))
    for _ in range(rng.randrange(0, 2)):                     # a real tag under other linework: no outline read
        cx, cy = slots.pop()
        words.append(w("W1", cx, cy))
        truth.append((cx, cy))
    for _ in range(rng.choice([0, 0, 1])):                   # a real tag drawn with no text
        cx, cy = slots.pop()
        draw(hx(cx, cy, tl))
        truth.append((cx, cy))
    for _ in range(rng.randrange(0, 4)):                     # look-alikes: a wall-type mark
        cx, cy = slots.pop()
        words.append(w("W1", cx, cy))
        drawings.append(dia(cx, cy))
    for _ in range(rng.randrange(0, 2)):                     # the mark in a note
        cx, cy = slots.pop()
        words += [word("SEE", cx - 40, cy - 3, cx - 10, cy + 3), w("W1", cx, cy)]
    return words, drawings, truth


def answer_truthfully(g, truth, live):
    def is_tag(x, y):
        return any(abs(x - tx) < 8 and abs(y - ty) < 8 for tx, ty in truth)
    for _ in range(200):
        asked = open_questions([g])
        if not asked:
            return g
        assert_one_question_per_place([g])
        q = asked[0]
        if q["spot_id"] == Q.COMPLETE:
            found = [(r["x"], r["y"]) for r in live["read"]] + [(s["x"], s["y"]) for s in g["spots"] if s["answer"] == Q.YES]
            missing = [t for t in truth if not any(abs(t[0] - x) < 8 and abs(t[1] - y) < 8 for x, y in found)]
            g = Q.answer_spot(g, Q.COMPLETE, Q.FLOOR_ANSWER[q["verdicts"]["no" if missing else "yes"]], **WHO)
            continue
        ids = [p[1] for p in places_of(q)]
        spots = [s for s in g["spots"] if s["id"] in ids]
        tags = [is_tag(s["x"], s["y"]) for s in spots]
        button = next((b for b, v in q["verdicts"].items()
                       if (v == Q.V_TAG and all(tags)) or (v == Q.V_NOT_TAG and not any(tags))), None)
        if button is None:                                   # mixed: one by one
            assert Q.V_ONE_BY_ONE in q["verdicts"].values()
            q = q["singles"][0]
            s = next(s for s in g["spots"] if s["id"] == q["spot_id"])
            button = next(b for b, v in q["verdicts"].items() if v == (Q.V_TAG if is_tag(s["x"], s["y"]) else Q.V_NOT_TAG))
            spots = [s]
        for s in spots:
            g = Q.answer_spot(g, s["id"], Q.PLACE_ANSWER[q["verdicts"][button]], **WHO)
    raise AssertionError("never finished")


@pytest.mark.parametrize("block", range(8))
def test_over_random_pages_the_count_is_right_or_the_floor_is_named(block):
    asked = 0
    for seed in range(block * 60, block * 60 + 60):
        rng = random.Random(seed)
        words, drawings, truth = make_page(rng)
        g, live = read_page(words, drawings)
        if g is None or g["status"] != Q.READY:
            continue
        asked += 1
        g = answer_truthfully(g, truth, live)
        count, state = Q.confirmed_count(g), Q.state(g)
        assert count is None or count == len(truth), (seed, count, len(truth), state)
        if count is not None:
            continue
        if state == "complete":                              # finished without a number: only "nothing found", by name
            assert not live["read"] and not any(s["answer"] == Q.YES for s in g["spots"]), seed
        else:                                                # refused: the person said a tag is missing
            assert (g.get("completeness") or {}).get("answer") == Q.NO, (seed, state, "unfinished, no question left")
    assert asked >= 20


def test_a_bare_letter_mark_is_not_found_in_ordinary_writing():
    """"a mezzanine" is not door A. An oddly spelt bare letter is a place only where a tag's outline is drawn round it."""
    words = [w("A", 200, 100), word("a", 300, 397, 306, 403), word("mezzanine", 310, 397, 360, 403), w("(a)", 600, 100)]
    got = pts.printed_places(page(words, [hx(200, 100), hx(600, 100)]), ["A"])["A"]
    assert sorted(round(x) for x, _y in got) == [200, 600]
