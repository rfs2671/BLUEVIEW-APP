"""THE LAST LOOK'S CURES (review 2026-12-24): an Undo that comes back by itself, one tag held in two places, a file swapped and put
back, a schedule with a remark beside a mark, a tag with a number of its own, two marks in one tag, a hand written with no dash,
round tags in a row, two floors on one sheet, a second drawing on the sheet, a legend's sample. Made-up drawings only, read by
the real pass and asked about through the real routes (the repo is public)."""
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import test_a_person_confirms_what_the_drawing_read_cannot_settle as T  # noqa: E402
import test_review_1139d_answers_hold as H  # noqa: E402
import test_review_1139e_answers as E  # noqa: E402
from drawn_plan_world import DOORL, GLZ, TAGL, WTAG, Sheet, World, schedule  # noqa: E402
from lib import plan_openings as op  # noqa: E402
from lib import plan_search as S  # noqa: E402
from lib import plan_sheet_check as sc  # noqa: E402
from lib import plan_spot_questions as Q  # noqa: E402
from lib import plan_takeoff_export as X  # noqa: E402
from lib import plan_takeoff_plain as PL  # noqa: E402

import math  # noqa: E402

LAYERS = {"layers": (DOORL, TAGL, GLZ, WTAG), "no layers": ("", "", "", "")}
ALL = sorted(LAYERS)


# ── what a person took back stays taken back ─────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("ref,extra", [(E.GAP, []), ({}, [H.item([H.SPOT])])], ids=["a printed tag", "an outline"])
def test_an_undo_is_not_undone_by_the_copy_in_the_other_set(ref, extra):
    w = E.TwoSets(True, ref, extra).prepare()
    w.settle()
    w.prepare()
    assert w.count() == (10, "exact")
    E.undo(w, w.listed()["not_counted"][0], H.JOE)
    assert w.count() == (9, "at least")
    w.prepare()
    assert w.count() == (9, "at least") and not E.in_sets(w), "the answer that was taken back is counted again"
    assert E.places(w), "and nobody is asked"


def test_the_last_word_outlives_the_set_it_was_given_in():
    """Maria yes, Joe takes it back and says no; the filed sheet is replaced: the other set's copy says Joe's no"""
    w = E.TwoSets(True).prepare()
    w.settle()
    w.prepare()
    E.undo(w, w.listed()["not_counted"][0], H.JOE)
    w.say(E.places(w)[0], "no", H.JOE)
    w.hash[2], w.ref = "newfile", {}
    w.extra = [h for h in w.extra if h.get("track") == "post_co"]
    w.prepare()
    assert E.in_sets(w) == []


def test_one_tag_a_person_named_is_one_answer_when_a_later_reading_lists_it():
    w = H.World(extra=[H.item()]).prepare()
    x, y = T._live(2, "D36", 9, 10)["unseated"][0]
    w.tap(x + 3, y)
    w.settle()
    w.ref = dict(E.GAP)
    w.prepare()
    rows = w.listed()["not_counted"]
    assert len(rows) == 1, "one tag, two rows with an Undo each"
    E.undo(w, rows[0], H.JOE)
    w.say(E.places(w)[0], "no", H.JOE)
    w.settle()
    assert w.count() == (9, "exact")
    w.prepare()
    assert w.count() == (9, "exact")


def test_a_no_given_again_outlives_a_wrong_file_put_in_and_taken_out():
    w = H.World(E.GAP, extra=[H.item()]).prepare()
    at = E.at_of(w)
    w.say(E.places(w)[0], "no")
    w.settle()
    w.ref, w.extra = {}, [H.item(more=[{"x": at[0], "y": at[1], "mark": "D36", "noun": "door"}])]
    w.rows(10, at)
    w.prepare()
    w.say(E.places(w)[0], "no", H.JOE)
    w.settle()
    assert w.count() == (9, "exact")
    w.hash[2] = "other"
    w.prepare()
    w.hash[2] = T.FILE_HASH
    w.prepare()
    assert w.count() == (9, "exact") and w.count("D36", "Building", "") == (10, "exact")


def test_a_reading_of_other_tags_with_the_same_numbers_is_asked_anew():
    """the place a person named is read now, and one that was read is not: the question is about that one"""
    w = H.World(E.GAP, extra=[H.item()])
    a, b = (900.0, 320.0), (700.0, 900.0)
    base = [(100.0 + 40 * i, 70.0) for i in range(8)]

    def reading(read, left):
        w.live[(2, "D36")] = {"read": [{"x": x, "y": y, "box": (x - 10, y - 10, x + 10, y + 10), "shape": "rect", "text": "D36"}
                                       for x, y in base + [read]], "unseated": [left]}
        w.extra = [H.item(more=[{"x": x, "y": y, "mark": "D36", "noun": "door"} for x, y in base + [read]])]
        w.rows(9, read)
        w.prepare()
    reading(b, a)
    w.settle()
    assert w.count() == (10, "exact")
    reading(a, b)
    q, = E.places(w)
    assert (w.groups()[0]["spots"][0]["x"], w.groups()[0]["spots"][0]["y"]) == b
    w.say(q, "no")
    w.settle()
    assert w.count() == (9, "exact")


# ── the schedule ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def door_schedule(cells, head="DOOR #"):
    return [{"name": "DOOR SCHEDULE", "columns": [head, "SIZE", "MATERIAL"], "rows": [[c, "3'-0\" x 7'-0\"", "HOLLOW METAL"] for c in cells],
             "tier": "text_layer", "sheet_number": "A-601.00"}]


@pytest.mark.parametrize("head", ["DOOR #", "MARK"])
@pytest.mark.parametrize("remark", ["entr.", "(E)", "EXT.", "ENTRY", "*", "PAIR"])
def test_a_remark_beside_a_mark_loses_no_mark(remark, head):
    f, = op.families(door_schedule([f"D1 {remark}", "D2", "D3"], head)).values()
    assert f["tags"] == ["D1", "D2", "D3"]


@pytest.mark.parametrize("cells, read", [(["D1 (E)", "D1", "D2"], ["D1", "D2"]), (["D1 LOBBY", "D2", "D3"], ["D2", "D3"])])
def test_a_remark_is_never_guessed(cells, read):
    """two rows of one mark, or a word that is on no list: the row stays as it is printed, is read as no mark, and is named"""
    f, = op.families(door_schedule(cells)).values()
    assert f["tags"] == read and f["odd_rows"] == [cells[0]]
    assert any(cells[0] in h["detail"] and "was not read as a mark" in h["detail"] for h in op.unit_health({"DOOR SCHEDULE": f}))


def test_a_schedule_the_app_could_not_read_is_not_said_to_have_no_numbers():
    why = PL.short_reason("Doors & windows", "the schedule has no identifier column: its items cannot be counted")
    assert "could be read in this schedule" in why and "has no item numbers" not in why


# ── one tag, more than one door ──────────────────────────────────────────────────────────────────────────────────────────
def doors(layer, marks=("D3",), n=5, kind="hex"):
    d, t, _g, _w = LAYERS[layer]
    s = Sheet()
    for j, m in enumerate(marks):
        for i in range(n):
            s.real(m, 120 + 120 * i, 150 + 130 * j, kind, door=d, tag=t)
    return s


def yes(mark):
    return lambda q: ("yes", mark if q.get("marks") else None)


@pytest.mark.parametrize("words", ["(2) D3", "D3 (2)", "2-D3", "(2)D3"])
@pytest.mark.parametrize("layer", ALL)
def test_a_tag_with_a_number_of_its_own_never_makes_an_exact_total(layer, words):
    d, t, _g, _w = LAYERS[layer]
    s = doors(layer).door(d, 614, 420).line(t, [(576, 390), (624, 390), (624, 410), (576, 410)]).text(t, words, 600, 400)
    w = World([s]).prepare()
    assert w.count()[1] == "at least"
    n, how = w.settle(yes("D3")).count()
    assert n in (5, 6) and how == "at least", "short, and said as exact"
    checks = [ln.check for ln in w.run(lambda: E.server._takeoff_for(E.D.PID))[0].lines if ln.tag.endswith("D3")]
    assert checks and all("may stand for more than one" in c for c in checks), checks


@pytest.mark.parametrize("words", ["A/B", "A&B", "A,B"])
@pytest.mark.parametrize("layer", ALL)
def test_one_tag_for_two_lettered_doors_is_asked(layer, words):
    d, t, _g, _w = LAYERS[layer]
    s = doors(layer, ("A", "B")).door(d, 614, 540).tag(words, 600, 520, "hex", t, 1.3)
    w = World([s], door_schedule(["A", "B"], "MARK")).prepare()
    assert w.count("type A") == (5, "at least") and w.count("type B") == (5, "at least")
    assert len([q for q in w.open() if q["kind"] == "spot"]) == 2


@pytest.mark.parametrize("words", ["(E)A", "(N) A", "A (E)"])
@pytest.mark.parametrize("layer", ALL)
def test_a_lettered_door_said_to_be_existing_is_asked(layer, words):
    d, t, _g, _w = LAYERS[layer]
    s = doors(layer, ("A", "B")).door(d, 614, 540).tag(words, 600, 520, "rect", t, 1.6)
    w = World([s], door_schedule(["A", "B"], "MARK")).prepare()
    assert w.count("type A") == (5, "at least") and w.open()


def test_letters_in_a_plain_word_are_no_tag():
    s = doors("no layers", ("A", "C")).text("", "A/C", 700, 520)
    w = World([s], door_schedule(["A", "C"], "MARK")).prepare()
    assert w.count("type A") == (5, "exact") and w.count("type C") == (5, "exact")


@pytest.mark.parametrize("words", ["D3L", "D3R", "D3 RH"])
@pytest.mark.parametrize("layer", ALL)
def test_a_hand_written_with_no_dash_is_that_marks_door(layer, words):
    d, t, _g, _w = LAYERS[layer]
    s = doors(layer).door(d, 614, 420).tag(words, 600, 400, "hex", t, 1.4)
    w = World([s]).prepare()
    assert w.count() == (5, "at least")
    assert w.settle(yes("D3")).count() == (6, "exact")


def test_a_type_with_its_own_letter_stays_its_own_type():
    assert op.compound_marks("D3A", {"D3": ""}) == [] and op.compound_marks("D3L", {"D3": "", "D3L": ""}) == []


# ── round tags in a row ──────────────────────────────────────────────────────────────────────────────────────────────────
def ring(s, words, x, y, r=9):
    s.line("", [(x + r * math.cos(math.pi * i / 12), y + r * math.sin(math.pi * i / 12)) for i in range(24)])
    return s.text("", words, x, y)


def windows_in_a_row():
    s = doors("no layers")
    for i in range(6):
        x = 150 + 150 * i
        ring(s, "W1" if i % 2 else "W2", x, 620)
        s.line("", [(x - 30, 650), (x + 30, 650), (x + 30, 656), (x - 30, 656)])
    return World([s], [schedule("DOOR", ["D3"]), schedule("WINDOW", ["W1", "W2"])]).prepare()


def test_round_tags_in_a_row_are_counted():
    """Circles in a row are a grid's only where the grid says so (its lines run out of them, or their labels run on): these say W1 and W2 in
    turn, so they are the windows' tags and nobody has to be asked."""
    w = windows_in_a_row()
    for _ in range(6):
        q = next((q for q in w.open() if q["kind"] != "complete" and q["verdicts"]["yes"] != "all_marked"), None)
        if q is None:
            break
        w.answer(q, q["verdicts"]["yes"]) if not q.get("marks") else w.answer(q, q["verdicts"]["yes"], "W1")
    assert w.count("W1", "Building")[0] == 3 and w.count("W2", "Building")[0] == 3


def test_no_sentence_says_there_is_nothing_to_count():
    raw = "W1 (WINDOW SCHEDULE): in the schedule, but not counted - no plan prints it in a tag symbol"
    why = PL.short_reason("Doors & windows", raw)
    assert "nothing to count" not in why and "no window tag for it could be read" in why


# ── two floors on one sheet ──────────────────────────────────────────────────────────────────────────────────────────────
def _row(sheet, page, n, count, kind="opening", fam="DOOR SCHEDULE"):
    return [{"record_type": "glyph", "page_id": page, "sheet_number": sheet, "sheet_title": sheet, "label": "D1",
             "payload": {"kind": kind, "track": "filed", "family": fam, "label_at": [10.0 * i, 5.0], "mech_count": count}}
            for i in range(n)]


def test_a_sheet_that_draws_two_floors_is_not_compared_with_half_of_itself():
    two = _row("A-101 [level 1]", "p", 3, 3) + _row("A-101 [level 2]", "p", 5, 5)
    assert S._invariant(two) == {}
    assert S._invariant(two[:-1]), "a row that is missing is still found"
    assert S._invariant(_row("M-101", "p", 3, 4, kind="ptac")), "and a mechanical sheet is checked as before"


def test_a_tag_outside_both_drawings_of_a_sheet_is_one_door():
    """what stands outside both drawings' boxes is seen by both reads of the sheet: it stays with the nearest"""
    def floor(n, box):
        return {"a_sheet": f"A-101 [level {n}]", "arch_p": {"page_id": "p", "viewport_bbox": box}}
    rec = lambda tag, x, y: {"tag": tag, "label_at": [x, y]}  # noqa: E731
    floors = [floor(1, [0, 0, 100, 100]), floor(2, [0, 200, 100, 300])]
    a, b, far = rec("D1", 50.0, 50.0), rec("D1", 50.0, 250.0), rec("D1", 130.0, 260.0)
    sheets = [("A-101 [level 1]", "", None, {"records": {"DOOR": [a, dict(far)]}}),
              ("A-101 [level 2]", "", None, {"records": {"DOOR": [b, dict(far)]}})]
    assert op._read_twice(floors, sheets) == {"A-101 [level 1]": [far]}
    assert op._read_twice(list(reversed(floors)), list(reversed(sheets))) == {"A-101 [level 1]": [far]}


def test_a_place_on_a_sheet_of_two_floors_is_not_said_to_wait_for_an_answer():
    """nobody is asked about such a sheet: the reason sends the person to the drawing. Another sheet's place is asked"""
    def said(sheet):
        rows = [dict(r, record_type="glyph", payload=dict(r["payload"], tag="D1")) for r in _row(sheet, "p", 3, 3)]
        health = dict(H.item([H.SPOT]), record_type="set_health", sheet=sheet, subject=sheet)
        got = [r for r in sc.mark_open(rows + [health]) if r.get("label") == "D1"]
        assert got and all(r["payload"]["open"] for r in got)
        return X._untagged_check(got, True), X._untagged_check(got, False)
    assert all("waiting for an answer" not in s and "look for them on the drawing" in s for s in said("A-101 [level 1]"))
    assert all("waiting for an answer" in s for s in said("A-102.00"))


# ── a second drawing on the sheet ────────────────────────────────────────────────────────────────────────────────────────
def second(layer, title, scale):
    d, t, _g, _w = LAYERS[layer]
    s = doors(layer, ("D3", "D4"), n=4).text("", "1ST FLOOR PLAN", 300, 420, 9).text("", "SCALE: 1/4\" = 1'-0\"", 300, 432, 6)
    s.real("D3", 1000, 560, "hex", door=d, tag=t).text("", title, 1000, 640, 9)
    return s.text("", scale, 1000, 652, 6) if scale else s


@pytest.mark.parametrize("title,scale", [("2 ENLARGED BATHROOM PLAN", "SCALE: 1/2\" = 1'-0\""), ("3 PARTIAL STREET ELEVATION", ""),
                                         ("ENLARGED STAIR PLAN", "SCALE: 1/2\" = 1'-0\"")])
@pytest.mark.parametrize("layer", ALL)
def test_a_second_drawing_that_repeats_a_door_is_never_an_exact_total(layer, title, scale):
    w = World([second(layer, title, scale)]).prepare()
    assert w.count("D3") == (5, "at least") and w.count("D3", "Building") == (5, "at least")
    assert w.count("D4") == (4, "exact"), "a mark that is not in the second drawing is not in doubt"
    ln = next(ln for ln in w.run(lambda: E.server._takeoff_for(E.D.PID))[0].lines if ln.tag == "Type D3" or ln.tag == "D3")
    assert "drawn twice" in ln.check and title in ln.check, ln.check


@pytest.mark.parametrize("words", ["SEE ENLARGED PLAN ON A-301", "SEE DETAIL 3", "TYPICAL FLOOR DETAILS ON SHEET A-501"])
def test_words_that_point_to_another_sheet_are_no_second_drawing(words):
    w = World([doors("layers").text("A-ANNO", words, 300, 230, 7)]).prepare()
    assert w.count() == (5, "exact")


# ── a legend's sample ────────────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("head", ["LEGEND", "DRAWING SYMBOLS", "KEY"])
@pytest.mark.parametrize("words", ["DOOR", "NEW DOOR", "DOOR KEY", "DOOR REFERENCE", "DOOR SIZE", "NEW DOOR - SEE SCHEDULE", "DOOR (SEE SCHEDULE)"])
@pytest.mark.parametrize("layer", ALL)
def test_a_legends_sample_is_no_door_whatever_the_legend_calls_it(layer, words, head):
    t = LAYERS[layer][1]
    s = doors(layer).text("", head, 1000, 400, 9).tag("D3", 960, 430, "hex", t)
    w = World([s.text("", words, 985 + len(words) * 1.7, 430, 6)]).prepare()
    n, how = w.count()
    assert n == 5, (n, how)


def test_a_door_beside_the_word_door_with_no_legend_is_still_counted():
    s = doors("no layers").tag("D3", 960, 430, "hex", "").text("", "DOOR", 990, 430, 6)
    assert World([s]).count()[0] == 6


# ── a question a person can answer ───────────────────────────────────────────────────────────────────────────────────────
def test_the_tags_of_a_schedule_the_app_could_not_read_are_not_asked_about():
    s = doors("no layers", ("A",)).tag("B", 700, 420).ops and doors("no layers", ("A", "B"))
    d = [dict(schedule("DOOR", []), marks=["A", "B"]), schedule("WINDOW", ["W1"])]
    for i in range(3):
        s.tag("W1", 200 + 200 * i, 620, "hex", "")
    w = World([s], d).prepare()
    asked = [m for q in w.open() for x in q.get("singles") or [q] for m in [x.get("marks")] if m]
    assert not asked, f"asked which mark an A door is, offering {asked}"


def test_a_mark_printed_twice_in_its_tag_is_not_asked_with_other_marks_to_choose_from():
    """A, struck twice for a heavy line, on a plan that never proves A: no mark offered would be a true answer"""
    s = doors("no layers", ("A", "B"))
    s.ops += [("text", "", o[2], o[3] + 2.5, o[4], o[5]) for o in s.ops if o[0] == "text"]
    for i in range(3):
        s.tag("W1", 200 + 200 * i, 620, "hex", "")
    w = World([s], door_schedule(["A", "B"], "MARK") + [schedule("WINDOW", ["W1"])]).prepare()
    asked = [m for q in w.open() for x in q.get("singles") or [q] for m in [x.get("marks")] if m and "A" not in m]
    assert not asked, f"asked which mark an A door is, offering {asked}"


def test_the_box_promises_no_count_the_three_questions_will_not_finish():
    """five marks, fourteen doors each that must be looked at: more than three questions hold"""
    marks = ["D1", "D2", "D3", "D4", "D5"]
    s = Sheet()
    for j, m in enumerate(marks):
        s.real(m, 60, 130 + 130 * j, door="", tag="")
        for i in range(14):
            s.door("", 144 + 76 * i, 150 + 130 * j, w=36).tag(f"{m}-L", 130 + 76 * i, 130 + 130 * j, "hex", "", 1.4)
    w = World([s], [schedule("DOOR", marks)]).prepare()
    out = w.listed()
    assert 0 < out["summary"]["open"] <= 3
    for _ in range(9):
        said = w.listed()["summary"]
        assert not said["would_finish"]["building"] and "would finish" not in said["banner"], said["banner"]
        assert bool(said["banner"]) == bool(said["open"])
        q = next(iter(w.open()), None)
        if q is None:
            break
        w.answer(q, q["verdicts"]["yes"])


def test_group_reads_key_names_the_places():
    item = {"reads": [{"x": 1.0, "y": 2.0, "mark": "D3"}]}
    assert Q.reads_key(item, "D3") != Q.reads_key({"reads": []}, "D3") and Q.reads_key(None, "D3") is None
