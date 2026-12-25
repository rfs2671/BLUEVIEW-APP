"""THE LAST LOOK AT 3a0569bf (review 2026-12-24): an unlisted tag one letter from a scheduled mark, a last look at a floor that
asks about tags the app does not count, one page of one file in two drawing sets, sentences that credit people with answers they
did not give, a room name taken for part of a tag. Made-up drawings only, through the real pass and the real routes (the repo is
public)."""
import copy
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import server  # noqa: E402
import test_a_person_confirms_what_the_drawing_read_cannot_settle as T  # noqa: E402
import test_review_1139d_answers_hold as H  # noqa: E402
import test_review_1139e_answers as E  # noqa: E402
import drawn_plan_world as D  # noqa: E402
from drawn_plan_world import DOORL, GLZ, TAGL, WTAG, Sheet, World, schedule  # noqa: E402
from lib import plan_openings as op  # noqa: E402
from lib import plan_sheet_check as sc  # noqa: E402
from lib import plan_spot_questions as Q  # noqa: E402
from lib import plan_takeoff_plain as PL  # noqa: E402

LAYERS = {"layers": (DOORL, TAGL, GLZ, WTAG), "no layers": ("", "", "", "")}
ALL = sorted(LAYERS)


def plan(layer, marks, odd=(), n=4, kind="rect", window=False):
    """`n` of each mark, and one of each `odd` tag, each at its own door (or window)"""
    d, t = LAYERS[layer][2:] if window else LAYERS[layer][:2]
    s = Sheet()
    for j, m in enumerate(marks):
        for i in range(n):
            s.real(m, 120 + 120 * i, 150 + 130 * j, kind, door=d, tag=t)
    for i, m in enumerate(odd):
        s.real(m, 640 + 120 * i, 540, kind, door=d, tag=t)
    return s


def lines(w):
    t = w.run(lambda: server._takeoff_for(D.PID))[0]
    return list(t.lines), list(t.refused)


def why(w, mark):
    return next((ln.check for ln in lines(w)[0] if ln.tag.replace("Type ", "") == mark), "")


# ── an unlisted tag one letter from a scheduled mark ───────────────────────────────────────────
@pytest.mark.parametrize("odd", ["D05E", "D5E", "D-05E", "D05F"])
@pytest.mark.parametrize("layer", ALL)
def test_an_unlisted_tag_that_starts_with_a_listed_mark_keeps_that_mark_at_least(layer, odd):
    w = World([plan(layer, ("D05", "D06"), (odd,))], [schedule("DOOR", ["D05", "D06"])]).prepare()
    assert w.count("D05") == (4, "at least"), f"{odd} is on the plan and in no schedule: it may be a D05"
    assert f"{odd} is printed on the plan and is not in the schedule: it may be a D05" in why(w, "D05")
    assert w.count("D06") == (4, "exact"), "nothing speaks against the D06 count"
    t = w.run(lambda: server._takeoff_for(D.PID))[0]
    said = " ".join(str(r) for r in PL.plain(t, t.height).rows if "D05" in str(r))
    assert f"{odd} is printed on the plan" in said, "the plain list gives another reason"


@pytest.mark.parametrize("layer", ALL)
def test_the_unlisted_tag_keeps_its_own_row(layer):
    """counted on its own where the drawing has door layers, named among the left out where it has none: as before"""
    w = World([plan(layer, ("D05", "D06"), ("D05E",))], [schedule("DOOR", ["D05", "D06"])]).prepare()
    assert w.count("D05E (size not shown)") == ((1, "exact") if layer == "layers" else None)
    assert layer == "layers" or [ln for ln in lines(w)[1] if ln.tag == "D05E"]


def test_such_a_tag_printed_where_no_outline_was_read_counts_against_the_mark_too():
    s = plan("no layers", ("D05", "D06"), ("D05E",))
    s2 = plan("no layers", ("D05", "D06"))
    s2.title = "PROPOSED 2ND FLOOR PLAN"
    s2.door("", 654, 560).text("", "D05E", 640, 540)
    w = World([s, s2], [schedule("DOOR", ["D05", "D06"])]).prepare()
    assert w.count("D05", level="2ND") == (4, "at least") and w.count("D06", level="2ND") == (4, "exact")


@pytest.mark.parametrize("layer", ALL)
def test_a_listed_longer_mark_changes_nothing(layer):
    w = World([plan(layer, ("D05", "D05E", "D06"))], [schedule("DOOR", ["D05", "D05E", "D06"])]).prepare()
    assert [w.count(m) for m in ("D05", "D05E", "D06")] == [(4, "exact")] * 3


@pytest.mark.parametrize("layer", ALL)
def test_a_printed_shorter_mark_no_schedule_lists_leaves_the_listed_longer_one_at_least(layer):
    w = World([plan(layer, ("D05E", "D06"), ("D05",))], [schedule("DOOR", ["D05E", "D06"])]).prepare()
    assert w.count("D05E") == (4, "at least") and w.count("D06") == (4, "exact")
    assert "D05 is printed on the plan and is not in the schedule: it may be a D05E" in why(w, "D05E")


@pytest.mark.parametrize("layer", ALL)
def test_windows_are_the_same(layer):
    w = World([plan(layer, ("W3", "W4"), ("W3A",), kind="hex", window=True)], [schedule("WINDOW", ["W3", "W4"])]).prepare()
    assert w.count("W3") == (4, "at least") and w.count("W4") == (4, "exact")
    assert "W3A is printed on the plan and is not in the schedule: it may be a W3" in why(w, "W3")


@pytest.mark.parametrize("said,d05,own", [("D05", 3, None), (None, 2, None)])
@pytest.mark.parametrize("layer", ALL)
def test_what_a_person_says_the_tag_is_settles_it_and_it_is_one_door(layer, said, d05, own):
    s = plan(layer, ("D05",), ("D05E",), n=2)
    w = World([s], [schedule("DOOR", ["D05", "D06"])]).prepare()
    look = next((q for q in w.open() if q["kind"] == "complete"), None)
    assert look, "the floor is looked at: D06 was never seen"
    E.tap(w, look, [(640, 540)])
    q = next(q for q in w.open() if q["kind"] != "complete")
    w.answer(q, q["verdicts"]["yes" if said else "no"], said)
    w.settle(lambda q: ("yes", None))
    assert w.count("D05") == (d05, "exact")
    assert w.count("D05E (size not shown)") == own, "one tag counted twice, or as what the person said it is not"
    assert not any("D05E" in str(ln.tag) for ln in lines(w)[1]), "it is called unlisted after a person said what it is"


def test_a_person_who_says_it_is_its_own_type_settles_it():
    w = World([plan("layers", ("D05",), ("D05E",), n=2)], [schedule("DOOR", ["D05", "D06"])]).prepare()
    E.tap(w, next(q for q in w.open() if q["kind"] == "complete"), [(640, 540)])
    q = next(q for q in w.open() if q["kind"] != "complete")
    w.answer(q, q["verdicts"]["yes"], "D05E")
    w.settle(lambda q: ("yes", None))
    assert w.count("D05") == (2, "exact") and w.count("D05E (size not shown)") == (1, "exact")


@pytest.mark.parametrize("text,listed,want", [
    ("D05E", "D05 D06", ["D05"]), ("D-5E", "D05", ["D05"]), ("D05 E", "D05", ["D05"]), ("D05/E", "D05", ["D05"]), ("D05", "D05E D05F", ["D05E", "D05F"]),
    ("D05EX", "D05", []), ("D05E", "D05 D05E", []), ("D15E", "D05", []), ("SD05E", "D05", []), ("D5", "D05", []), ("AB", "A", []), ("W3A", "D3 W3", ["W3"])])
def test_which_marks_an_unlisted_tag_may_be(text, listed, want):
    assert op.relatives_of(text, {m: "S" for m in listed.split()}) == want


# ── the last look asks about what the app counts ───────────────────────────────────────────────
def _table(kind, cells):
    return {"name": f"{kind} SCHEDULE", "columns": ["MARK", "SIZE", "MATERIAL"], "rows": [[c, "3'-0\" x 5'-0\"", "WOOD"] for c in cells],
            "tier": "text_layer", "sheet_number": "A-601.00"}


def _look(layer, windows, doors):
    """one of each tag: no tag shape can be learned from so few, so the floor is looked at"""
    d, t, g, wt = LAYERS[layer]
    s = Sheet()
    for j, m in enumerate(windows):
        s.real(m, 150, 150 + 130 * j, "hex", door=g, tag=wt)
    for i, m in enumerate(doors):
        s.real(m, 200 + 140 * i, 560, "rect", door=d, tag=t)
    return World([s], [_table("WINDOW", [*windows, "Z"]), _table("DOOR", doors)]).prepare()


@pytest.mark.parametrize("layer", ALL)
def test_a_floor_of_lettered_windows_and_numbered_doors_is_asked_about_its_windows_only(layer):
    w = _look(layer, ("A", "B"), ("1", "2", "3"))
    q = next(q for q in w.open() if q["kind"] == "complete")
    assert q["question"] == "Are all the window tags on this floor circled?" and q["tags"] == "window"
    assert "does not count door tags" in q["help"] and "door or window" not in q["help"]
    w.settle(lambda q: ("yes", None))
    assert w.count("type A") == (1, "exact") and w.count("type B") == (1, "exact"), "an honest yes finishes the windows"


@pytest.mark.parametrize("layer", ALL)
def test_a_floor_whose_doors_and_windows_are_counted_is_asked_about_both(layer):
    q = next(q for q in _look(layer, ("W1",), ("D1", "D2")).open() if q["kind"] == "complete")
    assert q["question"] == "Are all the door and window tags on this floor circled?" and "tags" not in q


@pytest.mark.parametrize("fams,kinds", [(["DOOR SCHEDULE"], {"door"}), (["DOOR AND WINDOW SCHEDULE"], {"door", "window"}), (["OPENINGS"], set()),
                                        (["WINDOW SCHEDULE", "OPENINGS"], set()), ([], set())])
def test_the_kinds_a_schedule_is_about(fams, kinds):
    assert sc.kinds_counted(fams) == kinds


# ── one page of one file in two drawing sets ───────────────────────────────────────────────────
def _disputed(same):
    """a No in both sets, then a reading that reads the tag in both: it is looked at again"""
    w = E.TwoSets(same).prepare()
    at = E.at_of(w)
    for _ in range(6):
        qs = w.open()
        if not qs:
            break
        w.say(qs[0], "no" if qs[0]["kind"] != "complete" else "yes")
    w.ref, w.extra = {}, []
    w.rows(10, at)
    docs = w.db.plan_records.docs
    docs[:] = [d for d in docs if str(d.get("page_id")) != w.LATER]
    for r in [copy.deepcopy(d) for d in docs if str(d.get("page_id")) == T.OIDS[2]]:
        r.pop("_id", None)
        r["payload"]["track"] = "post_co"
        docs.append(dict(r, page_id=w.LATER, file_id="f-2", file_hash=w.hash2, drawing_track="post_co"))
    return w.prepare()


def _said(w):
    return {str(g.get("track") or "filed"): [s.get("answer") for s in g["spots"]] for g in w.groups()}


@pytest.mark.parametrize("button", ["yes", "no"])
def test_a_tag_read_since_a_no_is_looked_at_once_for_the_same_page_in_two_sets(button):
    w = _disputed(True)
    qs = [q for q in w.open() if q["kind"] != "complete"]
    assert len(qs) == 1, "the same picture of the same sheet is asked once per set"
    w.say(qs[0], button, user=H.JOE)
    assert not [q for q in w.open() if q["kind"] != "complete"], "answered, and asked again for the other set"
    assert _said(w) == {"filed": [button], "post_co": [button]}


def test_the_look_at_the_floor_is_asked_once_for_the_same_page_in_two_sets():
    w = E.TwoSets(True, extra=[H.item()]).prepare()
    g = next(g for g in w.groups() if g.get("track") == "post_co")
    g["read_symbols"] = [dict(r, x=r["x"] + 0.3) for r in g["read_symbols"]]      # read a hair apart: not one stored question
    w.say(next(q for q in w.open() if q["kind"] != "complete"), "yes")
    looks = [q for q in w.open()]
    assert [q["kind"] for q in looks] == ["complete"], [(q["kind"], q["question"]) for q in looks]
    w.say(looks[0], "yes")
    assert not w.open(), "the same picture with the same circles is looked at again for the other set"
    assert {(g["track"], g["completeness"]["answer"]) for g in w.groups()} == {("filed", "yes"), ("post_co", "yes")}


def test_another_file_is_another_drawing_and_holds_its_own_answer():
    w = _disputed(False)
    qs = [q for q in w.open() if q["kind"] != "complete"]
    assert len(qs) == 2, "two drawings, two questions"
    w.say(qs[0], "yes", user=H.JOE)
    assert sorted(a for v in _said(w).values() for a in v) == ["no", "yes"], "the answer leaked to a different drawing"
    assert len([q for q in w.open() if q["kind"] != "complete"]) == 1


def _q(track, spot, kind="spot", answer=None, tags=None):
    return dict({"kind": kind, "group_id": track, "spot_id": spot, "answer": answer}, **({"tags": tags} if tags else {}))


@pytest.mark.parametrize("change,left", [
    ({}, 1), ({"page_hash": "p2"}, 2), ({"tag": "D4"}, 2), ({"page_hash": None}, 2), ({"spots": [{"id": "s", "x": 110.0, "y": 50.0}]}, 2)])
def test_only_the_same_spot_of_the_same_page_is_one_question(change, left):
    a = {"track": "filed", "page_hash": "p1", "tag": "D3", "spots": [{"id": "s", "x": 100.0, "y": 50.0}]}
    b = dict(a, track="post_co", **change)
    got = sc.once_per_drawing([_q("b", "s"), _q("a", "s")], {"a": a, "b": b}, {})
    assert len(got) == left and any(q["group_id"] == "a" for q in got)


@pytest.mark.parametrize("shown,tags,left", [("same", "door", 1), ("other", "door", 2), ("same", "window", 2)])
def test_a_floor_is_looked_at_once_only_where_both_pictures_show_the_same(shown, tags, left):
    a = {"track": "filed", "page_hash": "p1", "tag": "D3", "spots": []}
    docs = {"a": a, "b": dict(a, track="post_co")}
    qs = [_q("a", Q.COMPLETE, "complete", tags="door"), _q("b", Q.COMPLETE, "complete", tags=tags)]
    assert len(sc.once_per_drawing(qs, docs, {("filed", "p1"): "same", ("post_co", "p1"): shown})) == left


def test_a_question_whose_twin_is_already_answered_is_still_shown():
    a = {"track": "filed", "page_hash": "p1", "tag": "D3", "spots": [{"id": "s", "x": 100.0, "y": 50.0}]}
    qs = [_q("a", "s", answer="yes"), _q("b", "s")]
    assert sc.once_per_drawing(qs, {"a": a, "b": dict(a, track="post_co")}, {}) == qs, "nobody could answer it any more"


# ── nobody is credited with an answer they did not give ────────────────────────────────────────
def _named_f1():
    """Maria taps a tag and names it F1; a later reading lists the place as a D36 it cannot read"""
    x, y = T._live(2, "D36", 9, 10)["unseated"][0]
    w = H.World(extra=[H.item()]).prepare()
    w.tap(x, y)
    w.say(next(q for q in w.open() if q["kind"] != "complete"), "yes", mark="F1")
    w.ref = {(2, "D36"): (9, 10)}
    return w.prepare()


def test_a_tag_named_f1_is_never_listed_as_not_a_d36_tag():
    w = _named_f1()
    rows = w.listed()["not_counted"]
    assert [r["why"].split(" on ")[0] for r in rows] == ['Maria Lopez answered "It is a tag: F1"'], [r["why"] for r in rows]


def test_an_f1_taken_back_leaves_no_answer_of_hers_behind():
    w = _named_f1()
    r = w.listed()["not_counted"][0]
    b = server.SpotAnswer(verdict="not_sure", shown=r["shown"], seen=r["seen"])
    w.run(lambda: server.answer_spot_question(T.PID, r["group_id"], r["spot_id"], b, current_user=H.JOE))
    assert not w.listed()["not_counted"], "Maria never said it is not a D36"


def _g(answers=(), floor=None):
    return {"tag": "D4", "noun": "door", "sheet_title": "1ST FLOOR PLAN", "sheet_number": "A-101", "status": Q.READY,
            "spots": [{"id": str(i), "x": 9.0 * i, "y": 0.0, "answer": a} for i, a in enumerate(answers)],
            **({"completeness": {"answer": floor}} if floor else {})}


@pytest.mark.parametrize("answers,floor,said", [((), None, ""), ((None, None), None, ""), (("yes", "yes", "no"), None, "2 yes, 1 no"),
                                                (("not_sure",), None, "1 not sure"), (("yes",), "no", '1 yes, "some are missing" to the last question')])
def test_the_app_speaks_of_answers_only_where_somebody_gave_one(answers, floor, said):
    g = _g(answers, floor)
    s = Q.read_by_app_sentence(g)
    assert Q.was_answered(g) == bool(said) and ("kept on record" in s) == bool(said) and "0 yes" not in s and "Your" not in s
    assert not said or f"({said})" in s, s


# ── a room name is no part of a tag ────────────────────────────────────────────────────────────
def test_a_room_name_beside_a_listed_tag_in_one_outline_is_not_a_type_of_its_own():
    s = plan("layers", ("D3", "D4"))
    s.outline("rect", TAGL, 640, 540, 5.0)
    s.text(TAGL, "BATH", 632, 536).text(TAGL, "D3", 652, 548)
    w = World([s], [schedule("DOOR", ["D3", "D4"])]).prepare()
    assert not [ln.tag for part in lines(w) for ln in part if "BATH" in str(ln.tag)]
    got = w.count("D3")
    assert got[1] != "exact" or got[0] == 5, "the D3 beside the room name is counted or asked about, never lost"
