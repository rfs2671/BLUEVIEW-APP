"""EF-1 (a fan), P1 (a partition) and R101 (a room) stand in the same outlines as the door tags. A mark no door schedule lists is
counted as a door only where a door is drawn at its tag and nothing else of the set has the mark; otherwise one question for the
kind of mark settles it on every floor. Made-up drawings and rows only."""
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


def _read(plans, others=None, schedules=(), other_sets=(), also=()):
    """the marks as the reading leaves them, from {sheet: (page, what was read)} and the set's other pages {sheet: page}"""
    said = {}
    op.sheet_checks([(s, "1", pg, got) for s, (pg, got) in plans.items()], C.FAMS, "filed", None, None, said)
    row = lambda s: {"file_id": "f", "page_number": s, "sheet_number": s}          # noqa: E731
    health = [{"kind": "plan_tag_not_in_schedule", "record_type": "set_health", "project_id": T.PID, "sheet": s, "subject": m, "track": "filed",
               op.FOUND_BY_SHAPE: True, "detail": "x", **op._by_shape(m, f, row(s), FAMS), "family": f["family"]}
              for s, marks in sorted(said.items()) for m, f in sorted(marks.items())]
    every = dict({s: pg for s, (pg, _g) in plans.items()}, **(others or {}))
    op.on_its_schedule(health + list(also), FAMS, [row(s) for s in every], lambda p: every[p["sheet_number"]] if p["sheet_number"] in every else
                       dict(other_sets)[p["sheet_number"]], schedules, [dict(row(s), file_id="g") for s, _pg in other_sets])
    return health


def _counted(health):
    return {(h["subject"], h["sheet"]): h["proven"]["count"] for h in health if h.get("proven")}


def _asked(health):
    return [q["question"] for q in mq.every("p", health, {}, prefix="wq-", stamp=lambda a, g: "")]


SCHEDULE = {"A-900": _text("DOOR SCHEDULE", "D1 36", "D3 32")}


@pytest.mark.parametrize("kind", SHAPES)
def test_a_mark_is_a_door_where_its_door_is_drawn_and_nothing_else_has_it(kind):
    got = _read({"A-101": _plan(kind, ["C01", "C01"], [1, 1])}, SCHEDULE)
    assert _counted(got) == {("C01", "A-101"): 2} and _asked(got) == []


@pytest.mark.parametrize("kind", SHAPES)
def test_no_door_at_one_of_its_places_is_no_proof_for_any_floor(kind):
    got = _read({"A-101": _plan(kind, ["C01", "C01"], [1, 1]), "A-102": _plan(kind, ["C01"], [0])}, SCHEDULE)
    assert _counted(got) == {} and _asked(got) == ["Is C01 a door tag?"]


@pytest.mark.parametrize("print_,as_", [("EF-2 EXHAUST FAN 75 CFM", "EF-2"), ("EF-1, 2 & 3", "EF-1, 2 & 3"), ("EF-1 THRU EF-4", "EF-1 THRU EF-4"),
                                        ("EF 2 BATH", "EF 2"), ("FANS EF-1/EF-2", "EF-1/EF-2"), ("(EF-2)", "EF-2"), ("EF-02", "EF-02")])
def test_any_other_page_that_has_the_mark_takes_the_proof_away(print_, as_):
    got = _read({"A-101": _plan("hex", ["EF-2"], [1])}, dict(SCHEDULE, **{"M-600": _text("SCHEDULE", print_)}))
    assert _counted(got) == {} and got[0]["unlisted_why"] == f"sheet M-600 prints {as_} too" and _asked(got) == ["Is EF-2 a door tag?"]


def test_what_only_looks_like_the_mark_takes_nothing_away():
    others = dict(SCHEDULE, **{"M-600": _text("EF-10 AEF-1 EF-1A EF 11 OF 1", "EF-2 THRU EF-9")})
    assert _counted(_read({"A-101": _plan("hex", ["EF-1"], [1])}, others)) == {("EF-1", "A-101"): 1}


def test_a_schedule_read_from_a_picture_a_picture_and_another_sets_page_are_looked_through_too():
    plan = {"A-101": _plan("hex", ["EF-1"], [1])}
    fans = {"name": "FAN SCHEDULE", "sheet_number": "M-601", "rows": [{"cells": ["EF-1", "75"]}, ["EF-2", 80]]}
    assert _read(plan, SCHEDULE, [fans])[0]["unlisted_why"] == "the FAN SCHEDULE on sheet M-601 has EF-1 too"
    assert _read(plan, dict(SCHEDULE, **{"M-601": _text()}))[0]["unlisted_why"] == "sheet M-601 could not be searched for it"
    assert _read(plan, SCHEDULE, (), [("M-601", _text("EF-1 FAN"))])[0]["unlisted_why"] == "sheet M-601 prints EF-1 too"
    # another set's copy of the same plan prints the same tags: nothing is learned from it
    assert _counted(_read(plan, SCHEDULE, (), [("A-101", plan["A-101"][0])])) == {("EF-1", "A-101"): 1}
    assert _read({"A-101": _plan("hex", ["S-201"], [1])}, dict(SCHEDULE, **{"S-201.00": _text("FRAMING")}))[0]["unlisted_why"] == "there is a sheet S-201.00"


def test_a_rooms_name_over_the_mark_and_a_door_that_is_another_tags():
    name = O.word("OFFICE", 88, 284, 112, 291)
    assert _read({"A-101": _plan("pill", ["R101"], [1], [name])}, SCHEDULE)[0]["unlisted_why"] == "a room's name stands at it"
    # EF-1 beside D3's own door: the nearest door is D3's
    ws, dr, reads = [], [], []
    for i in range(4):
        ws.append(O.mark_word("D3", 100 + 80 * i, 100))
        dr += [_outline("hex", 100 + 80 * i, 100)] + _door(100 + 80 * i, 100)
        reads.append({"x": 100 + 80 * i, "y": 100})
    pg = O.page(ws + [O.mark_word("EF-1", 100, 136)], dr + [_outline("hex", 100, 136)])
    got = _read({"A-101": (pg, {"census": {"D3": {"read_at": reads}}, "legend": []})}, SCHEDULE)
    assert _counted(got) == {} and got[0]["unlisted_why"] == "no door or window of its own is drawn at it"


def test_a_row_of_the_door_schedule_that_was_not_read_is_said_and_nobody_is_asked():
    got = _read({"A-101": _plan("pill", ["C01", "C02"], [1, 0])}, {"A-900": _text("DOOR SCHEDULE", "D1 36", "C01 30", "C02 30")})
    assert _counted(got) == {} and _asked(got) == [] and [h["row_on"] for h in got] == ["A-900", "A-900"]


OTHERS = [(["EF-1", "EF-2", "EF-7"], "FAN SCHEDULE"), (["P1", "P2", "P4A"], "PLUMBING FIXTURE SCHEDULE"), (["WH-1"], "WATER HEATER SCHEDULE"),
          (["PTAC-2", "PTAC-3"], "PTAC SCHEDULE"), (["R101", "R102", "R204"], "ROOM FINISH SCHEDULE"), (["GL1", "GL2"], "GLAZING LEGEND"),
          (["S-201", "S-202"], "LIST OF DRAWINGS"), (["FD1", "SD1"], "LEGEND"), (["C1", "C12"], "COLUMN SCHEDULE"), (["WT3", "WT4"], "WALL TYPES")]


@pytest.mark.parametrize("seed", range(120))
def test_other_trades_wall_and_room_marks_in_every_outline_are_never_counted(seed):
    """marks of other things at random in the door tags' outline, some beside a drawn door, on several floors; each is in its own
    schedule or legend, read or a picture, or has no door drawn at it. Door marks among them are counted."""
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
    counted = {m: n for (m, _s), n in _counted(got).items()}
    assert not set(counted) & set(strange), (proof, counted)
    assert sum(n for (m, _s), n in _counted(got).items() if m == "K05") == (0 if proof == "picture" else mine)
    # one question for the kind, whatever its numbers, places and floors
    kinds = {mq.kind_of(m) for m in strange if where[m]} | ({"K"} if proof == "picture" and mine else set())
    qs = mq.every("p", got, {}, prefix="wq-", stamp=lambda a, g: "")
    assert len(qs) == len(kinds) and sum(q["count"] for q in qs) == sum(where.values()) + (mine if proof == "picture" else 0)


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
    # and one more of them, on a floor drawn later, is not asked about again
    w.db["plan_set_health"].docs += _read({"A-102.00": _plan("pill", ["C07"], [0])}, SCHEDULE)
    assert _qs(w) == [] and all("said it is not a door tag" in r for r in _reason(w, "C07"))


def test_a_yes_holds_for_the_places_it_was_given_on():
    w = _world()
    w.answer(_qs(w)[0], "these_are_tags")
    w.db["plan_set_health"].docs += _read({"A-102.00": _plan("pill", ["C07"], [0])}, SCHEDULE)
    assert [q["count"] for q in _qs(w)] == [4] and not any(ln.qty for ln in _lines(w, "C0"))


def test_not_sure_counts_nothing_and_stays_asked():
    w = _world()
    w.answer(_qs(w)[0], "not_sure")
    assert [q["answer"] for q in _qs(w)] == ["not_sure"] and not any(ln.qty for ln in _lines(w, "C0"))


def test_not_a_tag_said_of_one_place_before_settles_the_kind():
    w = _world()
    w.doc()["places"] = [{"id": "x", "x": 100.0, "y": 300.0, "words": "C01", "families": [T.FAMILY], "answer": "no", "answered_by_name": "Maria",
                          "answered_at": "2026-12-29T10:00:00+00:00"}]
    assert _qs(w) == [] and all("Maria" in r and "said it is not a door tag" in r for r in _reason(w, "C02"))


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
