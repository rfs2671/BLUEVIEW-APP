"""What a reviewer still lost with the ledger of printed widths: a dimension across the doorway, a width at a leaf in a thin wall,
a neighbour's width, a pair or a metric figure with no unit, a width beside a note in its own cell, two buildings that share a
mark; and an answer about one door written over all of them. Every drawing here is generated.
Run alone: python -m pytest tests/test_no_width_is_lost_beside_a_door.py"""
import math
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

fitz = pytest.importorskip("fitz")

import test_a_size_is_asked_only_when_in_doubt as two  # noqa: E402
import test_every_printed_width_is_accounted_for as led  # noqa: E402
from lib import plan_door_leaves as dl, plan_printed_widths as printed, plan_size_questions as sq, plan_takeoff_export as export  # noqa: E402
from test_a_door_is_counted_where_it_is_drawn import PPI  # noqa: E402

ONE, FIRST, SECOND, COLS, PAIR, Sheet = led.ONE, led.FIRST, led.SECOND, led.COLS, led.PAIR, led.Sheet
_job, _one_type, _asked, _by_door, _doubts, _words, _order = led._job, led._one_type, led._asked, led._by_door, led._doubts, led._words, led._order
SCHED, VIF = "2'-10\" x 8'-0\"", "WIDTH V.I.F."


class Wall(Sheet):
    """Doors that stand in a wall `thick` inches deep, and dimension lines with their ticks."""
    thick, run = 4.0, 60.0

    def walls(self, at, deg, gap):
        a = math.radians(deg)
        u, v, h = (math.cos(a), math.sin(a)), (-math.sin(a), math.cos(a)), self.thick * PPI / 2
        for start, away in ((0.0, -1), (gap, 1)):
            end = [(at[0] + u[0] * start + v[0] * s, at[1] + u[1] * start + v[1] * s) for s in (-h, h)]
            far = [(p[0] + away * u[0] * self.run, p[1] + away * u[1] * self.run) for p in end]
            for p, q in ((end[0], end[1]), (end[0], far[0]), (end[1], far[1])):
                self.page.draw_line(p, q, color=(0, 0, 0), width=1.4)

    def across(self, x0, x1, y, text):
        self.line((x0 - 4, y), (x1 + 4, y), door=False)
        for x in (x0, x1):
            self.line((x - 3, y + 3), (x + 3, y - 3), door=False)
            self.line((x, y - 14), (x, y + 4), door=False)
        self.text(((x0 + x1) / 2, y - 5), text)

    def stands(self, mark, drawn, at, text="", turn=0):
        self.door(at, drawn, turn=turn, text=text)
        self.walls(at, turn + 90, drawn * PPI)
        self.oval((at[0] + 30, at[1] - (60 if turn == -90 else 24)), mark)
        return self


def _used(items, mark="D-3"):
    return [(w["leaves"] * w["width_in"], w["count"]) for h in _by_door(items, mark) for w in h["by_width"]]


# ── a dimension across the doorway ─────────────────────────────────────────

@pytest.mark.parametrize("gap", [12, 20, 30, 45])
@pytest.mark.parametrize("drawn,text", [(36, "3'-0\""), (30, "2'-6\""), (36, '36"')])
def test_a_width_dimensioned_across_the_doorway_of_an_open_door_is_the_doors(tmp_path, drawn, text, gap):
    """The leaf stands open, square to the wall; the dimension line is drawn from jamb to jamb."""
    def plan():
        s = Sheet()
        s.door((400, 400), drawn, turn=-90, text="")
        s.oval((430, 340), "D-3")
        Wall.across(s, 400, 400 + drawn * PPI, 400 + gap, text)
        return s
    (q,) = _asked(_one_type(tmp_path, SCHED, "", plan()))
    assert q["count"] == 1 and text in q["question"] and q["suggested"] == "schedule"
    items = _one_type(tmp_path, SCHED, VIF, plan())
    assert not _asked(items) and _used(items) == [(float(drawn), 1)]


@pytest.mark.parametrize("gap", [12, 30, 45])
def test_a_pairs_dimension_across_both_its_leaves_is_the_pairs(tmp_path, gap):
    def plan():
        s = Sheet()
        s.bifold((400, 400), 36, text="")
        s.oval((430, 378), "D-3")
        Wall.across(s, 400, 400 + 72 * PPI, 400 - gap, "6'-0\"")
        return s
    (q,) = _asked(_one_type(tmp_path, "5'-0\" x 8'-0\"", "PAIR", plan()))
    assert "6'-0\"" in q["question"]
    assert _used(_one_type(tmp_path, "5'-0\" x 8'-0\"", f"PAIR. {VIF}", plan())) == [(72.0, 1)]


def test_a_shorter_line_beside_the_doorway_is_named_for_what_it_is(tmp_path):
    """A 2'-6" line in front of a 36" doorway may be the floor space of a wheelchair: the line never claims it measures the doorway."""
    s = Sheet()
    s.door((400, 400), 36, turn=-90, text="")
    s.oval((430, 340), "D-3")
    Wall.across(s, 402, 402 + 30 * PPI, 430, "2'-6\"")
    said = _words(_one_type(tmp_path, "3'-0\" x 8'-0\"", "", s), "D-3")
    assert "2'-6\" is printed near it and not used: it is the length of a line drawn beside the doorway" in said and "across" not in said, said


# ── a thin wall, and no dimension line anywhere ────────────────────────────

@pytest.mark.parametrize("thick", [4.0, 4.875, 6.0, 8.0])
@pytest.mark.parametrize("drawn", [30, 36])
def test_the_leafs_own_line_and_the_walls_are_no_dimension_line(tmp_path, drawn, thick):
    s = Wall()
    s.thick = thick
    says = (24, 26, 28, 30, 32, 36, 38, 40)
    for i, w in enumerate(says):
        s.stands("D-3", drawn, (230 + 300 * (i % 5), 530 + 300 * (i // 5)), f'{w}"')
    items = _one_type(tmp_path, SCHED, VIF, s)
    said = _words(items, "D-3")
    for w in says:
        assert (float(w), 1) in _used(items) or f'{w}" is printed' in said, (w, said)


def test_a_dimension_line_has_an_end_mark_at_both_its_ends():
    """What ends in nothing is a wall, a leaf or a counter, however long it is."""
    word = [('30"', 95.0, 88.0, 113.0, 97.0, "ltr")]
    (mark,) = printed.marks(word)
    line = lambda a, b: {"items": [("l", a, b)], "layer": ""}                            # noqa: E731
    bare, half = [line((79, 100), (129, 100))], [line((79, 100), (129, 100)), line((76, 103), (82, 97))]
    ticked = half + [line((126, 103), (132, 97))]
    got = [printed.measured(mark, printed._near_lines([mark], d, 50 / 30).get(0) or [], 50 / 30) for d in (bare, half, ticked)]
    assert got[0] is None and got[1] is None and got[2] is not None


# ── the words after a width, and figures with no unit ──────────────────────

def _read(text):
    x, words = 0.0, []
    for w in text.split(" "):
        words.append((w, x, 0.0, x + 5 * len(w), 8.0, "ltr"))
        x += 5 * len(w) + 3
    return [k["v"] for k in printed.marks(words)]


@pytest.mark.parametrize("after", ["H.M.", "H.M. DOOR", "H.C.", "R.H.", "R.H.R.", "L.H.", "D.A.", "D-3", "H-1", "R&S", "WD.", "S.C.", "FPSC"])
def test_a_letter_that_begins_another_word_never_throws_a_width_away(after):
    assert _read(f"3'-0\" {after}") == [36.0] and _read(f'36" {after}') == [36.0]


@pytest.mark.parametrize("said", ["3'-0\" H", "3'-0\" HIGH", "3'-0\" R", "3'-0\" DEEP", "3'-0\" DIA", "HEAD 3'-0\""])
def test_a_height_a_radius_and_a_depth_are_still_no_widths(said):
    assert _read(said) == []


@pytest.mark.parametrize("text,feet", [("(2)3068", 72), ("2-3068", 72), ("PR 3068", 72), ("6068", 72), ("72", 72), ("6-0", 72), ("2/3'-0\"", 72)])
@pytest.mark.parametrize("remark", ["PAIR", f"PAIR. {VIF}"])
def test_a_pairs_width_with_no_unit_is_used_asked_or_named(tmp_path, text, feet, remark):
    items = _one_type(tmp_path, "5'-0\" x 8'-0\"", remark, Sheet().put("D-3", 36, text, PAIR))
    said = _words(items, "D-3")
    assert (float(feet), 1) in _used(items) or _asked(items) or (text in said and "not used" in said and "sheet A-101" in said), said


@pytest.mark.parametrize("remark", ["", VIF])
def test_a_metric_figure_with_no_unit_is_named_with_its_place(tmp_path, remark):
    cols = ("DOOR TYPE", "SIZE (mm)", "MATERIAL", "REMARKS")
    rows = [["D-1", "915 x 2100", "HM", ""], ["D-3", "865 x 2100", "WD", remark]]
    items = _job(tmp_path, [(ONE, "A-900", cols, rows)], {FIRST: Sheet().put("D-3", 34, "765").put("D-3", 30, "765")})
    said = _words(items, "D-3") + " ".join(q["question"] for q in _asked(items))
    assert "765" in said and "sheet A-101" in _words(items, "D-3")
    assert "it has no unit" in _words(items, "D-3") or _asked(items) or (30.0, 1) in [(round(v, 0), n) for v, n in _used(items)]


# ── a width printed at a V.I.F. door, beside another door ──────────────────

@pytest.mark.parametrize("remark", [VIF, ""])
@pytest.mark.parametrize("pier", [6, 10])
def test_a_width_at_one_door_never_goes_to_the_next_in_silence(tmp_path, remark, pier):
    """28" stands at D-3. The next door, D-4, is drawn 28" wide and has no width of its own."""
    s = Wall()
    s.run = pier * PPI / 2
    s.stands("D-3", 34, (400, 400), '28"')
    y = 400 + (34 + pier) * PPI
    s.door((400, y), 28, turn=0, text="")
    s.walls((400, y), 90, 28 * PPI)
    s.oval((475, y + 4), "D-4")
    rows = [["D-1", "3'-0\" x 8'-0\"", "HM", ""], ["D-3", SCHED, "WD", remark], ["D-4", "2'-4\" x 8'-0\"", "WD", ""]]
    said = _words(_job(tmp_path, [(ONE, "A-900", COLS, rows)], {FIRST: s}), "D-3")
    assert '28"' in said and "sheet A-101" in said, said


# ── notes ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("cell", ["2'-10\" (EXIST.) x 8'-0\"", "2'-10\" (VERIFY) x 8'-0\"", "2'-10\" FIELD VER. x 8'-0\"", "2'-10\" (SEE PLAN) x 8'-0\"", "2'-10\" U.O.N. x 8'-0\""])
def test_a_note_inside_the_size_cell_never_makes_the_width_unread(tmp_path, cell):
    items = _one_type(tmp_path, cell, "", Sheet().put("D-3", 30, '30"').put("D-3", 34))
    if (30.0, 1) in _used(items):
        return                                      # the note is certainly the width's
    (q,) = _asked(items)
    assert q["suggested"] is None and cell in q["question"] and q["count"] == 1


def test_a_word_that_says_nothing_of_a_doubt_leaves_the_schedules_size_suggested(tmp_path):
    (q,) = _asked(_one_type(tmp_path, "2'-10\" TYP. x 8'-0\"", "", Sheet().put("D-3", 30, '30"')))
    assert q["suggested"] == "schedule" and "2'-10\"" in q["question"]


@pytest.mark.parametrize("cell", ["2'-10\" MIN. x 8'-0\"", "2'-10\" (1) x 8'-0\""])
def test_a_width_with_a_limit_or_a_foot_note_is_asked(tmp_path, cell):
    (q,) = _asked(_one_type(tmp_path, cell, "", Sheet().put("D-3", 30, '30"')))
    assert "2'-10\"" in q["question"] and '30"' in q["question"]


@pytest.mark.parametrize("remark", ["FINISH VARIES", "LOCATION VARIES", "FIELD PAINTED", "DOOR CHECK", "SWING VARIES, SEE PLAN", "COLOR VARIES"])
def test_a_note_about_something_else_is_not_quoted_as_one_about_the_size(tmp_path, remark):
    (q,) = _asked(_one_type(tmp_path, SCHED, remark, Sheet().put("D-3", 30, '30"')))
    assert remark not in q["question"] + q["help"] and q["suggested"] == "schedule"


@pytest.mark.parametrize("head", ["V.I.F.", "FIELD VERIFY"])
@pytest.mark.parametrize("tick,noted", [("X", True), ("YES", True), ("\u2713", True), ("", False), ("NO", False), ("-", False)])
def test_a_ticked_verify_column_is_a_note(tmp_path, head, tick, noted):
    rows = [["D-1", "3'-0\" x 8'-0\"", "", ""], ["D-3", SCHED, tick, ""]]
    items = _job(tmp_path, [(ONE, "A-900", ("DOOR TYPE", "SIZE", head, "REMARKS"), rows)], {FIRST: Sheet().put("D-3", 30, '30"')})
    if not noted:
        (q,) = _asked(items)
        assert q["suggested"] == "schedule"
        return
    asked = _asked(items)
    assert _used(items) == [(30.0, 1)] or (len(asked) == 1 and asked[0]["suggested"] is None and head in asked[0]["question"])


@pytest.mark.parametrize("remark", ["HOLLOW CORE V.I.F.", "MATCH EXISTING", "FRAME V.I.F."])
def test_a_note_that_cannot_be_placed_is_asked_though_the_leaf_is_drawn_as_scheduled(tmp_path, remark):
    items = _one_type(tmp_path, SCHED, remark, Sheet().put("D-3", 34, '30"').put("D-3", 34))
    (q,) = _asked(items)
    assert remark in q["question"] and q["suggested"] is None and q["count"] == 1 and '30"' in q["question"]


# ── one door of many ───────────────────────────────────────────────────────

def _five(tmp_path):
    plan = Sheet().put("D-3", 30, '30"')
    for _ in range(4):
        plan.put("D-3", 34)
    return _one_type(tmp_path, SCHED, "", plan)


def test_the_question_and_the_line_say_what_becomes_of_the_doors_with_no_width(tmp_path):
    items = _five(tmp_path)
    (q,) = _asked(items)
    assert "1 of 5 doors" in q["where"] and "The other 4 stay 2'-10\"" in q["where"]
    said = _words(items, "D-3")
    assert re.search(r"\(to settle\) doors 1 \(A-101: 1\)", said) and "2'-10\" doors 4" in said, said


@pytest.mark.parametrize("choice", ["plan:1x30", "schedule", sq.FRAME, "architect", "not_sure"])
def test_an_answer_about_one_door_is_never_written_over_the_others(tmp_path, choice):
    items = _five(tmp_path)
    (q,) = _asked(items)
    (line,) = [x for x in _order(two._answer(items, q, choice), "D-3") if x.scope == export.BUILDING]
    assert line.qty == 5
    if choice == sq.FRAME:                          # the schedule's 2'-10" has the frame in it: no door of the type is that wide
        assert "order the door 2'-6\" wide for every door of the type, 2'-10\" is with its frame" in line.check and "stay" not in line.check
        return
    assert re.search(r"1 door\b|doors 1 ", line.check) and re.search(r"The 4 doors|doors 4", line.check), line.check
    if choice in ("plan:1x30", "schedule"):
        assert "The 4 doors with no width printed stay 2'-10\"" in line.check and "at the 1 door where" in line.check
    split = re.search(r"Sizes by door: (.*?)(?:\\. |;|$)", line.check)
    if split:
        assert "." not in split.group(1) and sum(int(n) for n in re.findall(r"(?:doors|not given) (\d+)", split.group(1))) == 5


# ── two drawing sets, two buildings ────────────────────────────────────────

def test_two_sets_with_one_disagreement_each_are_two_questions_that_name_their_set(tmp_path):
    rows = [["D-1", "3'-0\" x 8'-0\"", "HM", ""], ["D-3", SCHED, "WD", ""]]
    filed = _job(tmp_path, [(ONE, "A-900", COLS, rows)], {FIRST: Sheet().put("D-3", 30, '30"')})
    bid = _job(tmp_path, [(ONE, "A-900", COLS, rows)], {FIRST: Sheet().put("D-3", 30, '30"')}, track="post_co")
    asked = _asked(filed + bid)
    assert len(asked) == 2 and asked[0]["question"] != asked[1]["question"]
    ans = {q["group_id"]: dict(sq.answer_doc(q, "schedule"), answered_by="u", answered_by_name="Ann A", answered_at="2026-12-24T15:00:00+00:00") for q in asked}
    after = sq.every("p", filed + bid, ans)
    for field in ("question", "architect_line", "chosen", "finishes", "name"):
        a, b = (q[field] for q in after)
        assert a != b and "City-filed drawings" in a and "Latest drawings" in b, (field, a, b)     # as the order list calls them
    assert sq.already(after[0], ans[after[0]["group_id"]]) != sq.already(after[1], ans[after[1]["group_id"]])
    (only,) = _asked(filed)
    assert "drawings" not in only["question"]                        # one set: nothing to tell apart


def test_a_question_about_a_drawn_width_names_its_set_too():
    from lib import plan_width_questions as wq
    item = lambda track: {"kind": wq.ITEMS, "class": "untagged", "confirm_width_in": 20, "count": 2, "track": track, "sheet": "A-101", "places": [[0, 0, 9, 9]]}   # noqa: E731
    a, b = wq.every("p", [item("filed"), item("post_co")], None, {"post_co": "the owner's set"})
    assert {a["question"], b["question"]} == {'Is this a 20" door (the filed set)?', 'Is this a 20" door (the owner\'s set)?'}
    assert wq.every("p", [item("filed")])[0]["question"] == 'Is this a 20" door?'


A = lambda note="": (two.BLDG_A, "A-900", COLS, [two._row("D-1", 36), two._row("D-2", 38, note)])                             # noqa: E731
B = (two.BLDG_B, "B-900", COLS, [two._row("D-1", 36), two._row("D-2", 34)])


def _of_a(first, second):
    return {("A-101", "BUILDING A 1ST FLOOR PLAN"): Sheet().put("D-2", first, f'{first}"').put("D-1", 36, '36"'),
            ("A-102", "BUILDING A 2ND FLOOR PLAN"): Sheet().put("D-2", second, f'{second}"')}


def test_two_buildings_with_one_mark_the_question_and_the_answer_reach_the_order_list(tmp_path):
    items = _job(tmp_path, [A(), B], _of_a(36, 36))
    (q,) = _asked(items)
    assert "3'-2\"" in q["question"] and "building A" in q["question"]
    said = _words(items, "D-2")
    assert "to settle" in said and '36"' in said and "sheet B-900" not in said, said
    after = _words(two._answer(items, q, "schedule"), "D-2")
    assert "Size chosen" in after and "3'-2\"" in after and "to settle" not in after, after


def test_two_buildings_with_one_mark_the_widths_of_a_vif_type_reach_the_order_list(tmp_path):
    items = _job(tmp_path, [A(VIF), B], _of_a(30, 38))
    said = _words(items, "D-2")
    # (a mark two buildings' schedules list is counted in none, so no size has a number of doors to order: the widths and their place are said)
    assert not _asked(items) and '30" at 1 door (sheet A-101)' in said and "every other door of the type is 3'-2\"" in said, said
    assert "no door is counted by this mark" in said and "check the opening on site" in said, said


# ── panels on two tracks ───────────────────────────────────────────────────

def _panels(tmp_path, room, over, side, swing=False):
    """Two 28" leaves in line, `over` inches past each other and `side` inches apart, a wall square to them at each end."""
    from test_a_door_is_counted_where_it_is_drawn import Plan
    s, x, y, n = Plan("DOORS"), 400.0, 400.0, 28 * PPI
    s.leaf((x, y), (x + n, y), 1.9)
    x2 = x + n - over * PPI
    s.leaf((x2, y + side * PPI), (x2 + n, y + side * PPI), 1.9)
    if swing:
        s.swing((x, y), n, 0, 1)
        s.swing((x2 + n, y + side * PPI), n, 180, 1)
    for wx in (x - room * PPI, x2 + n + room * PPI):
        for d in (0, 4 * PPI):
            s.page.draw_line((wx + d, y - 90), (wx + d, y + 90), color=(0, 0, 0), width=1.4)
    s.text((x + 20, y + 18), '28"')
    s.text((x2 + n - 20, y + 18), '28"')
    page = s.read(tmp_path)
    from lib import plan_tag_symbols as pts
    return dl.openings(page, pts.word_frame(page)[0], PPI)


@pytest.mark.parametrize("room", [1, 3, 12])
def test_two_panels_that_pass_each_other_in_a_closet_are_sliding_and_not_two_doors(tmp_path, room):
    (door,) = [o for o in _panels(tmp_path, room, over=5, side=1.3) if not o.get("elevator")]
    assert door["sliding"] and door["width_in"] is None and "sliding panels" in door["why"]


def test_two_doors_that_swing_into_a_corridor_stay_two_doors(tmp_path):
    got = _panels(tmp_path, 1, over=-6, side=1.3, swing=True)
    assert len(got) == 2 and not any(o["sliding"] for o in got)


# ── whose answer it is ─────────────────────────────────────────────────────

def test_only_the_person_who_asked_the_architect_is_told_so(tmp_path):
    items = _five(tmp_path)
    (q,) = _asked(items)
    ans = {q["group_id"]: dict(sq.answer_doc(q, "architect"), answered_by="u-1", answered_by_name="Ann A", answered_by_role="admin", answered_at="2026-12-24T15:00:00+00:00")}
    (own,), (other,) = sq.every("p", items, ans, me="u-1"), sq.every("p", items, ans, me="u-2")
    assert own["mine"] and own["waiting_words"].startswith("You asked the architect on Dec 24.")
    assert not other["mine"] and other["waiting_words"].startswith("Ann A, admin, asked the architect on Dec 24.")
    (nobody,) = sq.every("p", items, ans)
    assert not nobody["mine"] and "You" not in nobody["waiting_words"] and not (q["mine"] or q["waiting_words"])
