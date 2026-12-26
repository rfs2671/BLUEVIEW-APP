"""A WIDTH IS READ WHERE A PERSON READS IT: under a door's tag wherever the tag stands, in the middle of a pair's doorway, in every way a
length is typed. A remark the code does not know is quoted and no size is suggested. An answer never says more or less than the person
did. Every drawing here is generated. Run alone: python -m pytest tests/test_a_width_is_read_where_a_person_reads_it.py"""
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

fitz = pytest.importorskip("fitz")

import test_a_size_is_asked_only_when_in_doubt as two  # noqa: E402
import test_every_printed_width_is_accounted_for as led  # noqa: E402
from lib import plan_printed_widths as printed, plan_schedule_any as psa, plan_size_questions as sq, plan_takeoff_export as export  # noqa: E402

PPI, Sheet, _asked, _one_type, _order, _words = led.PPI, led.Sheet, led._asked, led._one_type, led._order, led._words
VIF, TEN = "WIDTH V.I.F.", "2'-10\" x 8'-0\""


class Hall(Sheet):
    """Doors in a wall that runs across, their leaves open into the room above it."""

    def put_in(self, mark, drawn, texts=(), pair=False, tag=None, under=None, at=None):
        """`texts`: (text, how far off the wall) in the middle of the doorway. `tag`: how far below the wall the mark stands, `under` the
        text under the mark, as one label with it."""
        at = at or (220 + 300 * (self.n % 5), 320 + 260 * (self.n // 5))
        self.n += 1
        wide = drawn * PPI * (2 if pair else 1)
        self.walls(at, 0, wide)
        leaf = (drawn - (1 if pair else 2)) * PPI
        for hinge, way in ((at, 1), ((at[0] + wide, at[1]), -1))[:2 if pair else 1]:
            self.leaf(hinge, (hinge[0], hinge[1] - leaf), 1.9 * way)
            self.swing(hinge, drawn * PPI, -90, way)
        mid = at[0] + wide / 2
        for text, off in texts:
            self.label((mid, at[1] - off), text)
        if tag is None:
            self.oval((mid, at[1] + 16), mark)
        else:
            self.oval((mid, at[1] + tag), mark)
            self.label((mid, at[1] + tag + 13), under)
        return self

    def label(self, at, text):
        self.page.insert_text((at[0] - fitz.get_text_length(text, fontsize=7) / 2, at[1] + 2), text, fontsize=7)


def _building(items, mark="D-3"):
    (line,) = [ln for ln in _order(items, mark) if ln.scope == export.BUILDING]
    return line


# ── where it is printed ────────────────────────────────────────────────────

@pytest.mark.parametrize("off", [6, 14, 30])
@pytest.mark.parametrize("text,inches", [("6068", 72), ("(2)3068", 72), ("PR 3068", 72), ("6'-0\"", 72), ("(2) 3'-0\"", 72)])
def test_a_size_in_the_middle_of_an_open_pairs_doorway_is_the_pairs(tmp_path, text, inches, off):
    """Both leaves stand open: the middle of the doorway is a whole leaf from either one."""
    items = _one_type(tmp_path, "5'-0\" x 6'-8\"", "PAIR", Hall().put_in("D-3", 36, [(text, off)], pair=True))
    (q,) = _asked(items)
    assert [c["width_in"] for c in q["choices"] if "width_in" in c] == [60, inches] and q["suggested"] == "schedule"
    noted = _one_type(tmp_path, "5'-0\" x 6'-8\"", "PAIR. " + VIF, Hall().put_in("D-3", 36, [(text, off)], pair=True))
    (h,) = led._by_door(noted, "D-3")
    assert not _asked(noted) and [w["leaves"] * w["width_in"] for w in h["by_width"]] == [inches]


@pytest.mark.parametrize("text", ["5'-0\"", '60"', "5068", "PR 2'-6\""])
def test_a_size_in_a_pairs_doorway_that_the_leaves_contradict_is_named(tmp_path, text):
    items = _one_type(tmp_path, "6'-0\" x 6'-8\"", "PAIR", Hall().put_in("D-3", 36, [(text, 0)], pair=True))
    assert not _asked(items) and f"{text} is printed at it and not used" in _words(items, "D-3")


@pytest.mark.parametrize("tag", [14, 20, 26])
@pytest.mark.parametrize("drawn,text,inches", [(30, "2668", 30), (30, "2-6", 30), (30, "2668 HM", 30), (30, "30x80", 30), (34, "2668", 30), (24, '30"', 30), (26, "2'-10\"", 34), (34, '28"', 28)])
def test_a_width_under_the_doors_own_tag_is_that_doors(tmp_path, tag, drawn, text, inches):
    items = _one_type(tmp_path, "3'-0\" x 8'-0\"", VIF, Hall().put_in("D-3", drawn, tag=tag, under=text))
    (h,) = led._by_door(items, "D-3")
    assert [w["width_in"] for w in h["by_width"]] == [inches]
    plain = _one_type(tmp_path, "3'-0\" x 8'-0\"", "", Hall().put_in("D-3", drawn, tag=tag, under=text))
    said = _words(plain, "D-3")
    if inches == drawn:
        assert len(_asked(plain)) == 1
    else:
        assert not _asked(plain) and f"{text} is printed at it and not used: the leaf is drawn about {drawn - 2}\" wide" in said and "sheet A-101" in said


def test_a_width_under_one_of_two_tags_side_by_side_is_that_tags_door(tmp_path):
    for right in (28, 30):
        plan = Hall().put_in("D-3", 34, tag=20, under='28"', at=(300, 300)).put_in("D-1", right, at=(300 + 34 * PPI + 14 * PPI, 300))
        items = _one_type(tmp_path, TEN, "", plan)
        assert '28" is printed at it and not used' in _words(items, "D-3") and '28" is printed' not in _words(items, "D-1").replace(_words(items, "D-3"), "")
        # (that the leaf at D-1 is itself DRAWN about 28" wide is the ledger's own remark, and true)


def _opening(mark, *leaves):
    """An opening as the leaf reader gives it: `leaves` as (hinge, tip), 36 inches each."""
    ls = [{"a": a, "b": b, "len": 60.0, "hinge": a} for a, b in leaves]
    xs, ys = [p[0] for lf in leaves for p in lf], [p[1] for lf in leaves for p in lf]
    return {"leaves": ls, "n": len(ls), "drawn_in": 36.0, "width_in": None, "box": (min(xs), min(ys), max(xs), max(ys)), "tags": [{"text": mark, "x": xs[0] + 20, "y": max(ys) + 40}]}


def _said(text, x, y):
    out = []
    for w in text.split(" "):
        out.append((w, x, y - 4, x + 4.5 * len(w), y + 4, "ltr"))
        x += 4.5 * len(w) + 3
    return out


def test_the_end_of_a_long_label_stands_at_the_door():
    """The middle of 2'-8" x 8'-0" is a leaf away from the door that its end stands at."""
    door = _opening("D-3", ((290, 100), (290, 160)))
    (one,) = printed.ledger([door], _said("2'-8\" x 8'-0\"", 195, 130), [], 60 / 36.0, wanted=["D-3"])
    assert (one["own"] or one["spare"][0])["text"] == "2'-8\" X 8'-0\""


def test_a_pair_does_not_take_the_figure_of_the_door_beside_it_for_its_second_leaf():
    pair, single = _opening("D-1", ((100, 100), (100, 160)), ((220, 100), (220, 160))), _opening("D-2", ((290, 100), (290, 160)))
    got = printed.ledger([pair, single], _said("3'-0\"", 108, 130) + _said("3'-0\"", 266, 130), [], 60 / 36.0, wanted=["D-1", "D-2"])
    assert got[1]["own"] and got[1]["own"]["v"] == 36 and got[0]["own"]["v"] == 36


def test_a_size_and_height_under_a_tag_is_that_doors_with_another_leaf_near_its_first_word():
    """36" x 84" under the tag of the door on the right: its first word stands nearer to the end of the leaf on the left."""
    left, right = _opening("D-1", ((200, 160), (258, 160))), _opening("D-2", ((262, 90), (322, 124)))
    right["tags"][0].update(x=290, y=176)
    left["tags"][0].update(x=230, y=130)
    got = printed.ledger([left, right], _said("36\" x 84\"", 266, 164), [], 60 / 36.0, wanted=["D-1", "D-2"])
    assert got[0]["own"] is None and got[1]["own"] and got[1]["own"]["v"] == 36 and got[1]["own"]["at_tag"]


def test_a_door_drawn_twice_keeps_the_size_under_its_tag():
    """The inner and the outer line of one leaf, read as two openings: the one with the tag has the width."""
    door, again = _opening("D-1", ((210, 172), (258, 198))), _opening("D-1", ((200, 166), (268, 204)))
    door["tags"][0].update(x=234, y=148)
    again.update(tags=[], width_in=30.0)
    got = printed.ledger([door, again], _said("30\" x 84\"", 208, 162), [], 60 / 36.0, wanted=["D-1"])
    assert got[0]["own"] and got[0]["own"]["v"] == 30 and got[0]["own"]["at_tag"]


def test_a_rooms_length_beside_a_tag_is_no_doors_width(tmp_path):
    for text in ("11'-6\"", "4 1/2\"", "36", "90"):
        items = _one_type(tmp_path, "3'-0\" x 8'-0\"", VIF, Hall().put_in("D-3", 30, tag=26, under=text))
        assert not any(h["by_width"] for h in led._by_door(items, "D-3")), text


# ── how it is spelled ──────────────────────────────────────────────────────

def _marks(text, metric=False):
    words, x = [], 0.0
    for w in text.split(" "):
        words.append((w, x, 0.0, x + 5.0 * len(w), 8.0, "ltr"))
        x += 5.0 * len(w) + 3.0
    return [(round(k["v"], 2), k["way"] and k["said"], bool(k["bare"])) for k in printed.marks(words, metric)]


@pytest.mark.parametrize("text,inches", [
    ("2'\u20136\"", 30), ("2'\u20146\"", 30), ("2'\u20116\"", 30), ("2'\u22126\"", 30), ("2\u00b4-6\"", 30), ("2'-8\u00bd\"", 32.5), ("32\u00bd\"", 32.5), ("32 \u00bd\"", 32.5), ("32.5\"", 32.5), ("2.5'", 30),
    ("D-3/30\"", 30), ("=2'-6\"", 30), ("30-INCH DOOR", 30), ("30 INCH", 30), ("2 FT 6 IN", 30), ("2FT-6IN", 30), ("3 FT.", 36), ("2'-6\" (W) x 6'-8\" (H)", 30), ("30\"W x 80\"H", 30), ("80\"H x 30\"W", 30),
    ("765 x 2100 mm", 30.12), ("765 mm x 2100 mm", 30.12), ("45 MIN. 30\"", 30), ("3'-0\" DBL ACTING", 36), ("3'-0\" DOUBLE ACTING", 36)])
def test_a_width_is_read_whole_in_every_way_it_is_typed(text, inches):
    got = _marks(text)
    assert [v for v, _said, _bare in got] == [inches] and got[0][1] is None and not got[0][2], got


@pytest.mark.parametrize("text", ["765x2100", "765 x 2100", "765W x 2100H", "2668", "2868", "21068", "30x80", "2-6 x 6-8"])
def test_a_size_with_a_doors_height_needs_no_unit(text):
    (got,) = _marks(text)
    assert not got[2] and got[0] in (30, 30.12, 32, 34)


@pytest.mark.parametrize("text", ["1234", "45", "2-2", "B-12", "5/8", "12x12", "24x36", "310x310", "EL. 30\"", "30\" R", "R 30\"", "+30\"", "CLG 8'-0\"", "2100"])
def test_what_is_no_size_is_not_one_now(text):
    assert not [g for g in _marks(text) if not g[2]]


@pytest.mark.parametrize("text", ["2668", "3068", "2468"])
def test_a_door_code_at_a_vif_door_is_its_width(tmp_path, text):
    plan = Hall().put_in("D-3", 34, [(text, 14)])
    (h,) = led._by_door(_one_type(tmp_path, TEN, VIF, plan), "D-3")
    assert [w["width_in"] for w in h["by_width"]] == [int(text[0]) * 12 + int(text[1])]
    assert f"{text} is printed at it and not used" in _words(_one_type(tmp_path, TEN, "", plan), "D-3")


@pytest.mark.parametrize("text", ["30\" R", "EL. 30\" DOOR"])
def test_a_figure_that_may_be_a_radius_is_the_width_of_a_leaf_drawn_so(tmp_path, text):
    plan = Hall().put_in("D-3", 30, [(text, 14)])
    (q,) = _asked(_one_type(tmp_path, TEN, "", plan))
    assert [c["width_in"] for c in q["choices"] if "width_in" in c] == [34, 30]
    assert [w["width_in"] for w in led._by_door(_one_type(tmp_path, TEN, VIF, plan), "D-3")[0]["by_width"]] == [30]


def test_a_schedule_cell_with_a_long_dash_or_a_small_half_is_read():
    assert psa.size_of("2'\u20136\" x 8'\u20130\"")[0] == 30 and psa.inches("2'-8\u00bd\"") == 32.5
    assert psa.typed("2'-6\" TO 2'-10\" \u2013 VERIFY") == "2'-6\" TO 2'-10\" \u2013 VERIFY"


# ── a pair whose row gives one leaf ────────────────────────────────────────

@pytest.mark.parametrize("text", ["(2) 3'-0\"", "6'-0\"", "3'-0\"", "6070", "3070"])
def test_a_row_of_one_leafs_width_with_pair_in_its_remarks_agrees_with_the_pair(tmp_path, text):
    items = _one_type(tmp_path, "3'-0\" x 7'-0\"", "PAIR", Hall().put_in("D-3", 36, [(text, 14)], pair=True))
    assert not _asked(items) and "disagree" not in _words(items, "D-3") and "not used" not in _words(items, "D-3")


# ── a note ─────────────────────────────────────────────────────────────────

def _drawn_30(tmp_path, remark, cell=TEN):
    return _one_type(tmp_path, cell, remark, Sheet().put("D-3", 30, '30"'))


UNKNOWN = ["SEE NOTE 3 FOR WIDTH", "WIDTH: SEE NOTE 3", "DOOR SIZE PER NOTE 2", "SEE NOTE 2 FOR DOOR SIZE", "WIDTH AS PER NOTE", "NOTE: WIDTH IS CLEAR", "NOTE: DOOR WIDTH 2'-10\"",
           "WIDTH DIFFERS PER UNIT", "SIZE T.B.C.", "2'-6\" AT BATHROOMS", "30\" AT CLOSETS", "ETR", "E.T.R.", "SIZES DIFFER", "DIFFERENT WIDTHS", "WIDTH CHANGES PER UNIT", "HOLD", "PENDING",
           "WIDTH U.N.O.", "SEE FLOOR PLAN", "WIDTH AS SHOWN", "SIZE AS INDICATED", "TO FIT OPENING", "CUT TO FIT", "CUSTOM SIZE", "SIZE BY MANUFACTURER", "F.V.", "SEE ARCH DWG FOR WIDTH",
           "RANGE 2'-6\" TO 2'-10\"", "UP TO 3'-0\"", "RELOCATE FROM UNIT 2", "BY LANDLORD", "XYZZY"]


@pytest.mark.parametrize("remark", UNKNOWN)
def test_a_remark_that_is_not_known_to_be_about_something_else_takes_the_suggestion_away(tmp_path, remark):
    items = _drawn_30(tmp_path, remark)
    (q,) = _asked(items)
    assert remark in q["question"] and q["suggested"] is None and not any(c["suggested"] for c in q["choices"]) and remark in _words(items, "D-3")


@pytest.mark.parametrize("cell", ["2'-10\" x 8'-0\" (E)", "2'-10\"\u00b9 x 8'-0\""])
def test_a_size_cell_with_something_beside_it_is_quoted(cell):
    assert sq.note_not_placed({"mark": "D-3", "size_text": cell, "width_in": 34.0, "cells": [["REMARKS", ""]], "words": ""})["text"] == sq._flat(cell)


@pytest.mark.parametrize("remark", ["", "SOLID CORE", "90 MIN. SELF CLOSING", "1 1/2 HR FPSC", "10\" KICK PLATE", "UNDERCUT 3/4\"", "12\"x12\" LOUVER", "PAIR", "B LABEL, PANIC HARDWARE", "HOLD OPEN", "DOOR CLOSER",
                                    "MIN. 32\" CLEAR", "HEIGHT 8'-0\"", "APARTMENT ENTRANCE", "PAINTED STEEL", "SWING VARIES, SEE PLAN", "W/ PEEPHOLE", "1 3/4\" THICK"])
def test_a_remark_about_something_else_leaves_the_schedules_size_suggested(tmp_path, remark):
    (q,) = _asked(_drawn_30(tmp_path, remark))
    assert q["suggested"] == "schedule", q["question"]


def test_a_remark_nobody_knows_is_no_line_of_a_type_nothing_is_wrong_with(tmp_path):
    items = _one_type(tmp_path, TEN, "BY LANDLORD", Sheet().put("D-3", 34, "2'-10\""))
    assert "LANDLORD" not in _words(items, "D-3") and not _asked(items)


# ── what an answer says ────────────────────────────────────────────────────

WHO = dict(answered_by="u-1", answered_by_name="Ann A", answered_by_role="admin", answered_at="2026-12-24T15:00:00+00:00")


def _answered(items, choice, **more):
    (q,) = _asked(items)
    answers = {q["group_id"]: dict(sq.answer_doc(q, choice), **WHO, **more)}
    return sq.apply("p", items, answers), sq.every("p", items, answers)[0]


def _sizes(items, mark="D-3"):
    line = _building(items, mark)
    split = re.search(r"Sizes by door: (.*?)(?:\. |;|$)", line.check)
    return line, split.group(1) if split else ""


def test_each_door_may_keep_the_width_the_plan_prints_at_it(tmp_path):
    items = _one_type(tmp_path, "3'-0\" x 8'-0\"", "", Sheet().put("D-3", 30, '30"').put("D-3", 30, '30"').put("D-3", 32, '32"').put("D-3", 36))
    (q,) = _asked(items)
    (each,) = [c for c in q["choices"] if c["value"] == sq.EACH]
    assert '30" at 2' in each["small"] and '32" at 1' in each["small"] and [c["small"] for c in q["choices"][1:3]] == ["the plan's size at 2 doors", "the plan's size at 1 door"]
    assert "One size is then ordered for all of these doors" in q["help"]
    after, now = _answered(items, sq.EACH)
    line, sizes = _sizes(after)
    assert '30" doors 2' in sizes and '32" doors 1' in sizes and "3'-0\" doors 1" in sizes and "to settle" not in line.check and "chosen by Ann A" in line.check
    assert '30" at 2 doors and 32" at 1 door' in now["chosen"] and now["answer"] == "yes"
    one, _now = _answered(items, "plan:1x30")
    line, sizes = _sizes(one)
    assert 'Also for the doors where the plan prints 32" (1 door)' in line.check and '30" doors 3' in sizes


def test_a_type_with_one_size_on_the_plan_has_no_such_button(tmp_path):
    (q,) = _asked(_drawn_30(tmp_path, ""))
    assert sq.EACH not in [c["value"] for c in q["choices"]] and sq.answer_doc(q, sq.EACH) is None


def test_the_bigger_one_with_its_frame_is_no_doors_width_at_any_door_of_the_type(tmp_path):
    items = _one_type(tmp_path, "3'-2\" x 8'-0\"", "", Sheet().put("D-3", 36, '36"').put("D-3", 38, "3'-2\"").put("D-3", 38).put("D-3", 38))
    (q,) = _asked(items)
    (frame,) = [c for c in q["choices"] if c["value"] == sq.FRAME]
    assert frame["small"] == 'order 36" for every door of this type'
    after, now = _answered(items, sq.FRAME)
    line, sizes = _sizes(after)
    assert line.qty == 4 and sizes == "" and "order the door 3'-0\" wide for every door of the type" in line.check and "stay" not in line.check
    assert '36", 4 doors' in now["chosen"] and "The bigger one, 3'-2\", includes the frame" in now["chosen"]


def test_the_bigger_one_on_the_plan_is_about_its_own_doors(tmp_path):
    items = _one_type(tmp_path, "2'-10\" x 8'-0\"", "", Sheet().put("D-3", 36, '36"').put("D-3", 34))
    (q,) = _asked(items)
    assert next(c["small"] for c in q["choices"] if c["value"] == sq.FRAME) == "order 2'-10\""
    after, _now = _answered(items, sq.FRAME)
    assert "stays 2'-10\"" in _building(after).check and "to settle" not in _building(after).check


def test_a_question_with_the_architect_says_no_answer_yet_and_takes_the_architects_own_size(tmp_path):
    items = _drawn_30(tmp_path, "")
    (q,) = _asked(items)
    assert sq.answer_doc(q, "other:32") is None                     # only the architect gives a size that neither sheet prints
    _after, waits = _answered(items, sq.ARCHITECT)
    assert {c["value"]: c["text"] for c in waits["choices"]}[sq.NOT_SURE] == "No answer yet"
    assert sq.answer_doc(waits, "other:32") == dict(sq.answer_doc(waits, "schedule"), choice="other:32", said="2'-8\"", width_in=32.0)
    assert not any(sq.answer_doc(waits, x) for x in ("other:3", "other:900", "other:", "other:32; x", "other:-32"))
    answers = {q["group_id"]: dict(sq.answer_doc(waits, "other:32"), **WHO, asked_architect={"answered_by_name": "Bob B", "answered_by_role": "pm", "answered_at": "2026-12-22T15:00:00+00:00"})}
    check = _building(sq.apply("p", items, answers)).check
    assert "Size chosen: 2'-8\" wide" in check and "as the architect's answer (asked by Bob B, pm, Dec 22)" in check and "to settle" not in check
    (now,) = sq.every("p", items, answers)
    assert now["picked"] == "other:32" and "2'-8\"" in [c["text"] for c in now["choices"]] and "This is what the architect answered" in now["chosen"]


def test_a_pair_among_single_doors_is_its_own_size_to_settle(tmp_path):
    plan = Hall().put_in("D-3", 30, [('30"', 14)]).put_in("D-3", 30, [('30"', 14)]).put_in("D-3", 32, [("(2)32\"", 14)], pair=True).put_in("D-3", 34)
    items = _one_type(tmp_path, TEN, "", plan)
    (q,) = _asked(items)
    line, sizes = _sizes(items)
    assert line.qty == 4 and "2'-10\" or 30\" (to settle) doors 2" in sizes and re.search(r"2'-10\" or pair of 32\" \(to settle\) doors 1", sizes) and "2'-10\" doors 1" in sizes, sizes
    assert q["count"] == 2 and "2 of 4 doors" in q["where"] and "1 other stays 2'-10\"" in q["where"] and "1 door with two 32\" leaves" in q["where"]


def test_the_screen_says_which_types_it_did_not_ask_about(tmp_path):
    rows = [["D-1", "3'-0\" x 8'-0\"", "HM", ""]] + [[f"D-{i}", TEN, "WD", ""] for i in range(2, 7)]
    plan = Sheet()
    for i, n in zip(range(2, 7), (4, 3, 2, 1, 1)):
        for _ in range(n):
            plan.put(f"D-{i}", 30, '30"')
    items = led._job(tmp_path, [(led.ONE, "A-900", led.COLS, rows)], {led.FIRST: plan})
    every = sq.every("p", items)
    shown = sq.limit(every)
    assert [q["tag"] for q in shown] == ["D-2", "D-3", "D-4"]
    assert sq.left_out(every, shown, sq.items_of(items)) == "2 more door types still have two sizes: D-5 and D-6. See the order list."
    assert sq.left_out(shown, shown, []) == ""


def test_a_question_says_why_there_are_more_doors_than_places(tmp_path):
    items = led._job(tmp_path, [(led.ONE, "A-900", led.COLS, [["D-1", "3'-0\" x 8'-0\"", "HM", ""], ["D-3", TEN, "WD", ""]])], {led.FIRST: Sheet().put("D-3", 30, '30"').put("D-3", 30, '30"')})
    for it in items:                                # one plan for three floors, as the census writes it
        if it.get("kind") == sq.DOUBT:
            it["by_width"] = [dict(w, count=3 * len(it["doubt_places"]), sheets={s: 3 * len(it["doubt_places"]) for s in w["sheets"]}) for w in it["by_width"]]
    (q,) = _asked(items)
    assert q["count"] == 6 and "One plan can stand for several floors: 2 places on the plans, 6 doors in the building" in q["where"]


def test_the_question_calls_a_set_as_the_order_list_does(tmp_path):
    rows = [["D-1", "3'-0\" x 8'-0\"", "HM", ""], ["D-3", TEN, "WD", ""]]
    filed = led._job(tmp_path, [(led.ONE, "A-900", led.COLS, rows)], {led.FIRST: Sheet().put("D-3", 30, '30"')})
    bid = led._job(tmp_path, [(led.ONE, "A-900", led.COLS, rows)], {led.FIRST: Sheet().put("D-3", 30, '30"')}, track="post_co")
    from lib.plan_takeoff_plain import SET_NAME
    asked = {q["track"]: q for q in _asked(filed + bid)}
    assert SET_NAME["filed"] in asked["filed"]["question"] and SET_NAME["latest"] in asked["post_co"]["question"]


def test_a_second_person_who_chose_the_same_is_told_so_and_not_that_it_was_lost(tmp_path):
    (q,) = _asked(_drawn_30(tmp_path, ""))
    said = sq.same_already(q, dict(sq.answer_doc(q, "schedule"), **WHO))
    assert said == "Door type D-3: Ann A already chose 2'-10\". It is saved." and "not saved" not in said
