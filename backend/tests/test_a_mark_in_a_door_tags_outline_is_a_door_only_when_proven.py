"""EF-1 (a fan), P1 (a partition) and R101 (a room) stand in the same outlines as the door tags. A mark no door schedule lists is
never counted by the app: a person is asked once for the kind of mark, and only a yes counts it, on every floor. Where the mark is
plainly another trade's thing nobody is asked and the line names where it is. Made-up drawings and rows only."""
import math
import random
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import test_a_look_is_asked_only_when_it_settles_something as L  # noqa: E402
from lib import plan_mark_questions as mq  # noqa: E402
from lib import plan_openings as op  # noqa: E402
from lib import plan_takeoff_plain as plain  # noqa: E402
from lib import plan_width_questions as wq  # noqa: E402

O, C, T = L.O, L.C, L.T
FAMS = {"DOOR SCHEDULE": {"kind": "door", "sheet": "A-900", "tags": ["D1", "D3", "D4"]}}
SHAPES = ("hex", "pill", "diamond", "hexagon")


def _outline(kind, x, y):
    if kind in ("hex", "pill"):
        return O.outline(kind, x, y)
    if kind == "diamond":
        pts = [(x - 11, y), (x, y - 8), (x + 11, y), (x, y + 8)]
    else:                                                   # a hexagon of six equal sides
        pts = [(x + 9 * math.cos(math.radians(60 * k)), y + 9 * math.sin(math.radians(60 * k))) for k in range(6)]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return {"layer": O.LAY, "rect": (min(xs), min(ys), max(xs), max(ys)), "colour": (0, 0, 0),
            "items": [("l", p, q) for p, q in zip(pts, pts[1:] + pts[:1])]}


def _door(x, y, layer="A-DOOR"):
    """a leaf of 24 and its swing, the hinge 12 left of and 14 below the tag"""
    hx, hy = x - 12, y + 14
    arc = [(hx + 24 * math.cos(math.radians(a)), hy + 24 * math.sin(math.radians(a))) for a in range(0, 91, 15)]
    lines = [((hx, hy), arc[0])] + list(zip(arc, arc[1:]))
    return [{"layer": layer, "colour": (0, 0, 0), "rect": (hx, hy, hx + 24, hy + 24), "items": [("l", a, b) for a, b in lines]}]


def _plan(kind, marks, doors, more=()):
    """a floor with four D3 at their doors and `marks` in the same outline, every other one 80 further on, `doors` of them at a door"""
    ws, dr, reads = [], [], []
    for i in range(4):
        ws.append(O.mark_word("D3", 100 + 80 * i, 100))
        dr += [_outline(kind, 100 + 80 * i, 100)] + _door(100 + 80 * i, 100)
        reads.append({"x": 100 + 80 * i, "y": 100})
    for i, m in enumerate(marks):
        ws.append(O.mark_word(m, 100 + 80 * i, 300))
        dr += [_outline(kind, 100 + 80 * i, 300)] + (_door(100 + 80 * i, 300) if doors[i] else [])
    return O.page(ws + list(more), dr), {"census": {"D3": {"read_at": reads}}, "legend": []}


def _text(*lines):
    """a page of print, one line under another"""
    return O.page([O.word(w, 50 + 40 * j, 50 + 20 * i, 80 + 40 * j, 58 + 20 * i) for i, ln in enumerate(lines) for j, w in enumerate(ln.split())], [])


def _read(plans, others=None, schedules=(), other_sets=(), also=(), page_of=None):
    """the marks as the reading leaves them, from {sheet: (page, what was read)} and the set's other pages {sheet: page}; `page_of`:
    {sheet: (the file's hash, its page)}, where they matter"""
    said = {}
    op.sheet_checks([(s, "1", pg, got) for s, (pg, got) in plans.items()], C.FAMS, "filed", None, None, said)
    row = lambda s: {"file_id": "f", **dict(zip(("file_hash", "page_number"), (page_of or {}).get(s, (None, s)))), "sheet_number": s}      # noqa: E731
    health = [{"kind": "plan_tag_not_in_schedule", "record_type": "set_health", "project_id": T.PID, "sheet": s, "subject": m, "track": "filed",
               op.FOUND_BY_SHAPE: True, "detail": "x", **op._by_shape(m, f, row(s), FAMS), "family": f["family"]}
              for s, marks in sorted(said.items()) for m, f in sorted(marks.items())]
    every = dict({s: pg for s, (pg, _g) in plans.items()}, **(others or {}))
    op.on_its_schedule(health + list(also), FAMS, [row(s) for s in every], lambda p: every[p["sheet_number"]] if p["sheet_number"] in every else
                       dict(other_sets)[p["sheet_number"]], schedules, [dict(row(s), file_id="g") for s, _pg in other_sets])
    return health


def _counted(health):
    return {(h["subject"], h["sheet"]): h["proven"]["count"] for h in health if h.get("proven")}


def _questions(health):
    return mq.every("p", health, {}, prefix="wq-")


def _asked(health):
    return [q["question"] for q in _questions(health)]


def _why(health):
    return {h.get("another_thing") or h.get("unlisted_why") for h in health}


SCHEDULE = {"A-900": _text("DOOR SCHEDULE", "D1 36", "D3 32")}


@pytest.mark.parametrize("kind", SHAPES)
def test_a_door_drawn_at_every_tag_is_no_count_only_a_better_question(kind):
    got = _read({"A-101": _plan(kind, ["C01", "K05", "C01", "C02"], [0, 1, 1, 1])}, SCHEDULE)
    assert _counted(got) == {}
    # the kind with a door at each place comes first, and the picture is of a place that has one
    qs = _questions(got)
    assert [q["question"] for q in qs] == ["Is K05 a door tag?", "Are C01 and C02 door tags?"] and "a door is drawn at it" in qs[0]["help"]
    assert qs[1]["places"][0]["mark"] == "C01" and qs[1]["places"][0]["box"][0] > 200 and [bool(p.get("door")) for p in qs[1]["places"]] == [True, True, False]


@pytest.mark.parametrize("print_", ["EF-1", "EF - 1", "EF -1", "EF\u20131", "EF\u20111", "EF_1", "EF#1", "EF NO.1", "EF: 1", "E.F.-1", "EF-1(TYP)", "EF-1/2",
                                    "EF-1,-2", "EF-01", "EF-001", "EF-1.", "TYPE-EF1", "(2)EF-1", "2-EF-1", "EF-3 TO EF-1", "EF-4 THRU 1", "EF-1 THRU EF-4", "EF-1, 2 & 3"])
def test_another_trades_mark_is_named_and_nobody_is_asked_however_it_is_spelled(print_):
    got = _read({"A-101": _plan("hex", ["EF-1", "EF-1"], [1, 1])}, dict(SCHEDULE, **{"M-600": _text("FAN SCHEDULE", print_ + " 75 CFM")}))
    assert _counted(got) == {} and _asked(got) == [] and [w[:17] for w in _why(got)] == ["sheet M-600 print"]


@pytest.mark.parametrize("print_", ["EF-1A&B", "EF-1X", "FAN 1 (EXH.)", "EF, 1"])
def test_a_spelling_nobody_thought_of_is_asked_about_and_never_counted(print_):
    got = _read({"A-101": _plan("hex", ["EF-1", "EF-1"], [1, 1])}, dict(SCHEDULE, **{"M-600": _text("FAN SCHEDULE", print_ + " 75 CFM")}))
    assert _counted(got) == {} and _asked(got) == ["Is EF-1 a door tag?"]


def test_what_is_not_plainly_another_trades_is_asked_about_with_what_was_found():
    plan = {"A-101": _plan("hex", ["EF-1"], [1])}
    ask = lambda *a, **k: (lambda got: (_asked(got), _why(got)))(_read(*a, **k))              # noqa: E731
    fans = {"name": "FAN SCHEDULE", "sheet_number": "M-601", "rows": [{"cells": ["EF-1", "75"]}, ["EF-2", 80]]}
    assert ask(plan, SCHEDULE, [fans]) == ([], {"the FAN SCHEDULE on sheet M-601 has EF-1 too"})
    # a remark in another mark's row, a door schedule, the architect's own sheet, a trade's plan that shows the set's doors: a person says
    assert ask(plan, SCHEDULE, [dict(fans, rows=[["AC-1", "OVER EF-1"]])]) == (["Is EF-1 a door tag?"], {"the FAN SCHEDULE on sheet M-601 has EF-1 too"})
    assert ask(plan, SCHEDULE, [dict(fans, name="DOOR HARDWARE")])[0] == ["Is EF-1 a door tag?"]
    assert ask(plan, dict(SCHEDULE, **{"A-200": _text("EF-1 FAN")})) == (["Is EF-1 a door tag?"], {"sheet A-200 prints EF-1 too"})
    assert ask(plan, dict(SCHEDULE, **{"M-101": _text("D3 EF-1")})) == (["Is EF-1 a door tag?"], {"sheet M-101 prints EF-1 too"})
    assert ask(plan, dict(SCHEDULE, **{"M-601": _text()})) == (["Is EF-1 a door tag?"], {"sheet M-601 could not be searched for it"})
    # a sheet nobody could look through hides nothing of what the others print
    assert ask(plan, dict(SCHEDULE, **{"M-600": _text(), "M-601": _text("EF-1 FAN")})) == ([], {"sheet M-601 prints EF-1 too"})
    assert ask(plan, SCHEDULE, (), [("M-601", _text("EF-1 FAN"))]) == ([], {"sheet M-601 prints EF-1 too"})
    # another set's copy of the same plan prints the same tags: nothing is learned from it
    assert ask(plan, SCHEDULE, (), [("A-101", plan["A-101"][0])]) == (["Is EF-1 a door tag?"], {None})
    assert ask({"A-101": _plan("hex", ["S-201"], [1])}, dict(SCHEDULE, **{"S-201.00": _text("FRAMING")})) == (["Is S-201 a door tag?"], {"there is a sheet S-201.00"})
    # one letter and a number stand on every trade's sheets for many things
    assert ask({"A-101": _plan("hex", ["C1"], [1])}, dict(SCHEDULE, **{"S-600": _text("C1 12X12")})) == (["Is C1 a door tag?"], {"sheet S-600 prints C1 too"})
    assert ask({"A-101": _plan("hex", ["C1"], [1])}, SCHEDULE, [{"name": "COLUMN SCHEDULE", "sheet_number": "S-600", "rows": [["C1", "12X12"]]}])[0] == []


def test_a_number_behind_a_dash_is_no_range_that_settles_a_mark():
    got = _read({"A-101": _plan("hex", ["EF-7"], [1])}, dict(SCHEDULE, **{"M-600": _text("EF-1 - 20 CFM")}))
    assert _asked(got) == ["Is EF-7 a door tag?"]


def test_the_question_about_a_mark_with_its_door_drawn_is_asked_before_the_others():
    from lib import plan_sheet_check as sc
    qs = _questions(_read({"A-101": _plan("hex", ["K05", "C01", "C01"], [1, 0, 0])}, SCHEDULE))
    kept, _chosen, left = sc.within_cap(qs, {}, lambda g: "filed", most=1)
    assert [q["tag"] for q in kept] == ["K05"] and [q["tag"] for q in left] == ["C01"]


def test_a_trades_plan_by_its_title_is_never_plain():
    words = [("EF-1", 50.0, 50.0, 80.0, 58.0)]
    row = {"file_id": "f", "page_number": 9, "sheet_number": "M-101"}
    where = lambda **more: mq.elsewhere(["EF-1"], {}, [dict(row, **more)], lambda p: words, (), ["D3"])["EF-1"][1]          # noqa: E731
    assert where(sheet_title="MECHANICAL SCHEDULES") and not where(sheet_title="1ST FLOOR MECHANICAL PLAN")


def test_a_rooms_name_over_the_mark_and_a_door_that_is_another_tags():
    name = O.word("OFFICE", 88, 284, 112, 291)
    assert _why(_read({"A-101": _plan("pill", ["R101"], [1], [name])}, SCHEDULE)) == {"a room's name stands at it"}
    # EF-1 beside D3's own door: the nearest door is D3's
    ws, dr, reads = [], [], []
    for i in range(4):
        ws.append(O.mark_word("D3", 100 + 80 * i, 100))
        dr += [_outline("hex", 100 + 80 * i, 100)] + _door(100 + 80 * i, 100)
        reads.append({"x": 100 + 80 * i, "y": 100})
    pg = O.page(ws + [O.mark_word("EF-1", 100, 136)], dr + [_outline("hex", 100, 136)])
    got = _read({"A-101": (pg, {"census": {"D3": {"read_at": reads}}, "legend": []})}, SCHEDULE)
    assert _counted(got) == {} and _why(got) == {"no door or window of its own is drawn at it"} and not got[0]["door_drawn"]


def test_a_row_of_the_door_schedule_that_was_not_read_is_said_and_nobody_is_asked():
    got = _read({"A-101": _plan("pill", ["C01", "C02"], [1, 0])}, {"A-900": _text("DOOR SCHEDULE", "D1 36", "C01 30", "C02 30")})
    assert _counted(got) == {} and _asked(got) == [] and [h["row_on"] for h in got] == ["A-900", "A-900"]


OTHERS = [(["EF-1", "EF-2", "EF-7"], "FAN SCHEDULE"), (["P1", "P2", "P4A"], "PLUMBING FIXTURE SCHEDULE"), (["WH-1"], "WATER HEATER SCHEDULE"),
          (["PTAC-2", "PTAC-3"], "PTAC SCHEDULE"), (["R101", "R102", "R204"], "ROOM FINISH SCHEDULE"), (["GL1", "GL2"], "GLAZING LEGEND"),
          (["S-201", "S-202"], "LIST OF DRAWINGS"), (["FD1", "SD1"], "LEGEND"), (["C1", "C12"], "COLUMN SCHEDULE"), (["WT3", "WT4"], "WALL TYPES")]


@pytest.mark.parametrize("seed", range(120))
def test_other_trades_wall_and_room_marks_in_every_outline_are_never_counted(seed):
    """marks of other things at random in the door tags' outline, some beside a drawn door, on several floors, whatever the rest of the
    set says of them; door marks among them are not counted either. Every one is in a question or named as another trade's."""
    r = random.Random(seed)
    kind, floors = r.choice(SHAPES), r.randint(1, 3)
    marks, title = r.choice(OTHERS)
    strange = r.sample(marks, r.randint(1, len(marks)))
    proof = r.choice(("print", "range", "cells", "picture", "no door"))
    plans, where, mine = {}, {m: 0 for m in strange}, 0
    for f in range(floors):
        put, doors = [], []
        for m in [r.choice(strange) for _ in range(r.randint(1, 3))]:
            where[m] += 1
            put.append(m)
            doors.append(proof != "no door" and r.random() < 0.8)
        n = r.randint(0, 1)
        mine += n
        order = list(zip(put + ["K05"] * n, doors + [True] * n))
        r.shuffle(order)
        plans[f"A-10{f + 1}"] = _plan(kind, [m for m, _d in order], [d for _m, d in order])
    lines = [f"{m} ITEM {i}" for i, m in enumerate(strange)]
    others, cells = dict(SCHEDULE), ()
    if proof == "print":
        others["X-900"] = _text(title, *lines)
    elif proof == "range":
        others["X-900"] = _text(title, *[f"{m.rstrip('ABC')} & 99" if m[-1].isdigit() else m for m in strange])
    elif proof == "cells":
        cells = [{"name": title, "sheet_number": "X-900", "rows": [[ln] for ln in lines]}]
    elif proof == "picture":
        others["X-900"] = _text()
    got = _read(plans, others, cells)
    assert _counted(got) == {}, proof
    # one question for the kind, whatever its numbers, places and floors
    asks = [h for h in got if h.get("is_it_a_door")]
    qs = _questions(got)
    assert len(qs) == len({mq.kind_of(h["subject"]) for h in asks}) and all(h.get("another_thing") for h in got if h not in asks)
    assert sum(q["count"] for q in qs) + sum(h["held"]["count"] for h in got if h not in asks) == sum(where.values()) + mine
    assert not mine or any("K05" in q["tag"] for q in qs)


# ── the question, its answer and the report ──
def _world(marks=("C01", "C02", "C01"), doors=(0, 0, 0)):
    w = L._world()
    w.db["plan_set_health"].docs += _read({"A-101.00": _plan("pill", list(marks), list(doors))}, SCHEDULE)
    return w


def _qs(w):
    return [q for q in w.questions() if q["group_id"].startswith("wq-k-")]


def _lines(w, tag):
    recs = w.run(lambda: L.C.server._glyph_evidence(T.PID, "", everything=True))
    tk = T.TX.build(recs, [], {})
    return [ln for ln in list(tk.lines) + list(tk.refused) if str(ln.tag).replace("Type ", "").startswith(tag)]


def _page(w):
    return str(plain.plain(T.TX.build(w.run(lambda: L.C.server._glyph_evidence(T.PID, "", everything=True)), [], {})))


def _cards(w):
    """every question of the set, those that have their answer too"""
    health = w.run(lambda: L.C.server._spot_health_docs(T.PID))
    return [q for q in wq.every(T.PID, wq.items_of(health), {d["_id"]: d for d in w.db[wq.COLLECTION].docs}) if q["group_id"].startswith("wq-k-")]


def _reason(w, tag):
    return {ln.reason for ln in _lines(w, tag) if ln.reason}


def test_one_question_and_a_yes_counts_every_one():
    w = _world()
    q, = _qs(w)
    assert (q["question"], q["count"], q["answer"]) == ("Are C01 and C02 door tags?", 3, None)
    assert "3 places, on sheet A-101.00" in q["where"] and "One answer settles all 3" in q["help"]
    assert not any(ln.qty for ln in _lines(w, "C0"))
    assert any("no door or window of its own is drawn at" in r and "A person has to say if these 2 are door tags" in r for r in _reason(w, "C01"))
    w.answer(q, q["verdicts"]["yes"])
    assert {(str(ln.tag).split()[0 if "Type" not in str(ln.tag) else 1], ln.qty) for ln in _lines(w, "C0") if ln.scope == "Floor"} == {("C01", 2), ("C02", 1)}
    assert _reason(w, "C0") <= {""} and _qs(w) == []


def test_a_no_leaves_them_out_on_every_floor_and_says_who_said_it():
    w = _world()
    before = {ln.tag: ln.qty for ln in w.lines()}
    w.answer(_qs(w)[0], "these_are_not_tags")
    assert _qs(w) == [] and not any(ln.qty for ln in _lines(w, "C0")) and {ln.tag: ln.qty for ln in w.lines()} == before
    assert all("said it is not a door tag" in r for r in _reason(w, "C0"))
    # and one more of them, on a floor drawn later, is not asked about again; the person is quoted for what they were asked
    w.db["plan_set_health"].docs += _read({"A-102.00": _plan("pill", ["C07"], [1])}, SCHEDULE)
    r, = _reason(w, "C07")
    assert _qs(w) == [] and "said C01 and C02 are not door tags, and C07 is the same kind of mark" in r


def _add(w, sheet, marks, kind="pill", doors=1):
    w.db["plan_set_health"].docs += _read({sheet: _plan(kind, marks, [doors] * len(marks))}, SCHEDULE)


def _checks(w, tag, scope):
    return [(ln.qty, str(ln.check), ln.minimum) for ln in _lines(w, tag) if ln.scope == scope and ln.qty]


def test_a_yes_holds_on_every_floor_and_the_line_says_so():
    w = _world()
    w.answer(_qs(w)[0], "these_are_tags")
    _add(w, "A-102.00", ["C01", "C07"])
    assert _qs(w) == [] and _reason(w, "C0") <= {""}
    (n, said, _m), = _checks(w, "C01", "Building")
    assert n == 3 and "said it is a door tag; also on sheet A-102.00, counted because Maria Lopez on " in said and "said C01 on sheet A-101.00 is a door tag" in said
    (n, said, _m), = _checks(w, "C07", "Building")
    assert n == 1 and "on sheet A-102.00, counted because Maria Lopez on " in said and "said C01 and C02 are door tags, and C07 is the same kind of mark" in said
    # the plain page says it too
    assert "said it is a door tag; also on sheet A-102.00, counted because Maria Lopez on " in _page(w)


def test_a_yes_goes_with_the_sheet_to_its_new_name():
    w = _world()
    w.answer(_qs(w)[0], "these_are_tags")
    w.db["plan_set_health"].docs = [h for h in w.db["plan_set_health"].docs if not str(h.get("subject")).startswith("C0")]
    _add(w, "A-102.00", ["C01", "C02", "C01"])
    assert _qs(w) == [] and [n for n, _s, _m in _checks(w, "C01", "Building") + _checks(w, "C02", "Building")] == [2, 1]


def test_it_is_asked_again_for_another_outline_and_the_yes_stands():
    w = _world()
    w.answer(_qs(w)[0], "these_are_tags")
    _add(w, "A-102.00", ["C01"], "diamond")
    q, = _qs(w)
    assert (q["question"], q["count"], q["answer"]) == ("Is C01 a door tag?", 1, None) and "sheet A-102.00" in q["where"]
    (n, said, least), = _checks(w, "C01", "Building")
    assert n == 2 and least and "C01 in another outline on sheet A-102.00 waits for an answer" in said
    # each outline has the answer it was given
    w.answer(q, "these_are_not_tags")
    (n, said, least), = _checks(w, "C01", "Building")
    assert (n, least) == (2, True) and "only the plans say it, the app found no second drawing that gives the number" in said and _qs(w) == [] and "C01 in another outline on sheet A-102.00 is not in the number: Maria Lopez on " in said


def test_not_sure_counts_nothing_and_stays_asked():
    w = _world()
    w.answer(_qs(w)[0], "not_sure")
    assert [q["answer"] for q in _qs(w)] == ["not_sure"] and not any(ln.qty for ln in _lines(w, "C0"))


def _place(w, word, at="2026-12-29T10:00:00+00:00", family=T.FAMILY, x=100.0, y=300.0):
    w.doc()["places"] = [{"id": "x", "x": x, "y": y, "words": word, "families": [family], "answer": "no", "answered_by_name": "Tom", "answered_at": at}]


def test_not_a_tag_said_of_one_place_before_settles_the_kind_in_that_outline():
    w = _world()
    _place(w, "C01")
    assert _qs(w) == [] and all("Tom" in r and "said it is not a door tag" in r for r in _reason(w, "C01"))
    assert all("said C01 on sheet A-101.00 is not a door tag" in r or "said C01 is not a door tag, and C02 is the same kind of mark" in r for r in _reason(w, "C02"))


def test_not_a_tag_said_of_something_else_settles_nothing():
    for more in ({"word": "C1", "family": "WINDOW SCHEDULE", "x": 500.0, "y": 500.0}, {"word": "C1", "x": 500.0, "y": 500.0},
                 {"word": "C01", "family": "WINDOW SCHEDULE", "x": 500.0, "y": 500.0}):
        for at in ("2026-12-29T10:00:00+00:00", "2099-01-01T10:00:00+00:00"):
            w = _world()
            _place(w, at=at, **more)
            assert [q["question"] for q in _qs(w)] == ["Are C01 and C02 door tags?"], more
            w.answer(_qs(w)[0], "these_are_tags")
            assert _checks(w, "C01", "Building")[0][0] == 2 and "Tom" not in str(_checks(w, "C0", "Building")), more


def test_a_yes_and_a_no_about_the_same_mark_the_newer_counts_and_the_older_is_named():
    w = _world()
    w.answer(_qs(w)[0], "these_are_tags")
    _place(w, "C01", at="2099-01-01T10:00:00+00:00")
    r, = {r for r in _reason(w, "C01")}
    assert "Tom on 1 Jan 2099 said it is not a door tag; before that Maria Lopez on " in r and r.endswith("said it is a door tag")
    assert _checks(w, "C02", "Building")[0][0] == 1                                  # (it says nothing of C02, which the person was shown)
    w = _world()
    w.answer(_qs(w)[0], "these_are_tags")
    _place(w, "C01", at="2020-01-01T10:00:00+00:00")
    (n, said, _m), = _checks(w, "C01", "Building")
    assert n == 2 and "said it is a door tag; before that Tom on 1 Jan 2020 said it is not a door tag" in said


def test_a_yes_for_a_mark_stands_when_another_trades_sheet_is_found_to_print_it_later():
    fan = dict(SCHEDULE, **{"M-600": _text("FAN SCHEDULE", "EF-1 75 CFM")})
    w = L._world()
    w.db["plan_set_health"].docs += _read({"A-101.00": _plan("pill", ["EF-1"], [1])}, fan)
    r, = _reason(w, "EF")
    assert _qs(w) == [] and r.endswith("so it is not counted: sheet M-600 prints EF-1 too, so it is taken for that")
    w = _world(("EF-1",), (1,))
    w.answer(_qs(w)[0], "these_are_tags")
    w.db["plan_set_health"].docs = [h for h in w.db["plan_set_health"].docs if h.get("subject") != "EF-1"] + _read(
        {"A-101.00": _plan("pill", ["EF-1", "EF-2"], [1, 1])}, dict(SCHEDULE, **{"M-600": _text("FAN SCHEDULE", "EF-1 & EF-2")}))
    (n, said, _m), = _checks(w, "EF-1", "Building")
    assert n == 1 and _checks(w, "EF-2", "Building") == [] and _qs(w) == []
    # what came to light since is said, on the plain page too, and goes when the person has seen it
    assert "said it is a door tag; now sheet M-600 prints EF-1 too, please look again" in said
    assert "now sheet M-600 prints EF-1 too, please look again" in _page(w)
    again, = _cards(w)
    assert again["answer"] == "yes" and again["asked"]["marks"] == ["EF-1"]
    w.answer(again, "these_are_tags")
    assert "look again" not in _checks(w, "EF-1", "Building")[0][1]


def test_a_door_table_that_was_not_read_is_not_said_to_leave_it_out_and_a_yes_still_counts():
    w = L._world()
    health = [{"kind": "schedule_table_not_read", "record_type": "set_health", "project_id": T.PID, "sheet": "A-901", "kind_of": "door", "track": "filed", "detail": "x"}]
    w.db["plan_set_health"].docs += _read({"A-101.00": _plan("pill", ["C01"], [0])}, SCHEDULE, also=health) + health
    q, = _qs(w)
    assert "the app could not read the marks of the table on sheet A-901" in q["help"] and all("sheet A-901" in r for r in _reason(w, "C01"))
    w.answer(q, "these_are_tags")
    floor, = [ln for ln in _lines(w, "C01") if ln.scope == "Floor"]
    assert floor.qty == 1 and "Not in the door schedule" not in str(floor.check) and "table on sheet A-901" in floor.check


def test_the_plain_page_says_it_in_the_same_words():
    w = _world(("C01",), (0,))
    r, = _reason(w, "C01")
    said = plain.short_reason("Doors & windows", r)
    assert "not counted" in said and "no door or window of its own is drawn at it" in said, said


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
