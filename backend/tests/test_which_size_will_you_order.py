"""The schedule gives a door type one width and the plan prints another. Every door is counted once; only the size is in
question. A type with a V.I.F. note at its WIDTH goes door by door and is never asked; any other type is one question,
the schedule's size suggested, both places in one picture. Every drawing here is generated.
Run alone: python -m pytest tests/test_which_size_will_you_order.py"""
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

fitz = pytest.importorskip("fitz")

from lib import plan_plan_tags as ppt  # noqa: E402
from lib import plan_search, plan_size_questions as sq  # noqa: E402
from lib import plan_takeoff_export as export, plan_takeoff_plain as plain  # noqa: E402
from test_a_door_is_counted_where_it_is_drawn import PPI, Plan  # noqa: E402

HIGH = "8'-0\""
FAMILY = "DOOR SCHEDULE"


# ── a set: one schedule sheet and its plans ────────────────────────────────

def _schedule(rows, columns=("DOOR #", "SIZE", "TYPE", "REMARKS")):
    return {"name": FAMILY, "columns": list(columns), "rows": [list(r) for r in rows], "tier": "text_layer", "sheet_number": "A-900"}


def _schedule_page(tmp_path, rows, drawn=None, seed=0):
    """The same table as printed, marks down the side; `drawn`: {mark: the words over its elevation}, each elevation with
    its mark under it, its width over it and its height turned sideways beside it."""
    doc = fitz.open()
    page = doc.new_page(width=1400, height=900)
    y = 480
    for r in rows:
        for x, cell in zip((80, 200, 420, 640), r):
            page.insert_text((x, y), cell, fontsize=9)
        y += 24
    for i, (mark, words) in enumerate((drawn or {}).items()):
        x = 160 + 200 * i
        page.draw_rect(fitz.Rect(x - 30, 100, x + 30, 260))
        page.insert_text((x - fitz.get_text_length(words, fontsize=9) / 2, 88), words, fontsize=9)
        page.insert_text((x + 48, 200), HIGH, fontsize=9, rotate=90)
        page.insert_text((x - 8, 290), mark, fontsize=9)
    return _open(doc, tmp_path)


def _open(doc, tmp_path):
    from lib.plan_page import PlanPage
    path = str(tmp_path / f"s{random.randrange(10**9)}.pdf")
    doc.save(path)
    return PlanPage(path, 1)


def _plan_page(tmp_path, doors, layer="DOORS"):
    """`doors`: (mark, the width drawn, the text printed at it, or None)."""
    plan = Plan(layer)
    for i, (mark, width, text) in enumerate(doors):
        at = (200 + 230 * (i % 7), 200 + 230 * (i // 7))
        plan.door(at, width, text=text or "")
        if mark:
            plan.oval((at[0] + 30, at[1] - 22), mark)
    return plan.read(tmp_path)


def _census(tmp_path, rows, plans, drawn=None, **kw):
    """The pass's items for the set: `plans` is {(sheet, title): doors}."""
    from lib import plan_openings as popen
    pages = [{"sheet_number": "A-900", "sheet_title": "DOOR SCHEDULE", "page_number": 1}]
    held = {"A-900": _schedule_page(tmp_path, rows, drawn)}
    for (sheet, title), doors in plans.items():
        pages.append({"sheet_number": sheet, "sheet_title": title, "page_number": 1})
        held[sheet] = _plan_page(tmp_path, doors, **kw)
    s = _schedule(rows)
    op = lambda p: held[p["sheet_number"]]                                              # noqa: E731
    items = sq.census([{"arch_p": p} for p in pages[1:]], op, [s], popen.families([s]), pages=pages)
    items = [dict(i, record_type="set_health", project_id="p") for i in items]
    return sq.stamp(items, {("filed", p["sheet_number"]): p for p in pages}, op), held


FIRST, SECOND, TYPICAL = ("A-101", "1ST FLOOR PLAN"), ("A-102", "2ND FLOOR PLAN"), ("A-104", "4TH, 5TH, 6TH FLOOR PLAN")
TWO_ROWS = [["D-1", "3'-0\" x 8'-0\"", "HM", ""], ["D-2", "3'-2\" x 8'-0\"", "HM", ""], ["D-3", "2'-10\" x 8'-0\"", "WD", ""]]


def _doubts(items):
    return [i for i in items if i["kind"] == sq.DOUBT]


def _split(items):
    return [i for i in items if i["kind"] == sq.BY_DOOR]


# ── what a note says, and where it must stand ──────────────────────────────

@pytest.mark.parametrize("cell", [
    "V.I.F. X 8'-0\"", "VIF x 8'-0\"", "VARIES X 8'-0''", "VARIES, V.I.F. X 8'-0''", "2'-10\" V.I.F. X 8'-0\"", "V.I.F.",
    "3'-0\" x 8'-0\" (V.I.F.)", "3'-0\" X 8'-0\", VERIFY IN FIELD", "FIELD VERIFY x 7'-0\"", "V. I. F. X 7'-0\""])
def test_a_note_at_the_width_of_a_size_cell(cell):
    assert sq.cell_says(cell)


@pytest.mark.parametrize("cell", ["3'-0\" X V.I.F.", "3'-0\" x VARIES", "3'-0\" X 8'-0\" V.I.F.", "3'-0\" x 8'-0\"", "", "SEE PLAN", "VIFTY"])
def test_a_note_at_the_height_alone_does_not_count(cell):
    assert not sq.cell_says(cell)


@pytest.mark.parametrize("words,said", [
    ("VERIFY WIDTH IN FIELD", True), ("WIDTH VARIES", True), ("V.I.F. WIDTH", True), ("WIDTH TO BE VERIFIED IN FIELD", True),
    ("VERIFY HEIGHT IN FIELD", False), ("HEIGHT VARIES", False), ("VERIFY IN FIELD", False), ("SELF CLOSING", False)])
def test_a_remark_counts_only_when_it_names_the_width(words, said):
    assert sq.words_say(words) is said


@pytest.mark.parametrize("words,said", [("V.I.F.", True), ("VARIES V.I.F.", True), ("2'-10\" V.I.F.", True), ("VERIFY IN FIELD", True),
                                        ("CONTRACTOR TO VERIFY ALL ROUGH OPENINGS IN FIELD", False), ("VARIES WITH STAIR", False)])
def test_a_note_is_the_note_and_nothing_else(words, said):
    assert sq.is_note(words) is said


# ── a V.I.F. type: door by door, and no question ───────────────────────────

VIF_ROWS = [["D-1", "3'-0\" x 8'-0\"", "HM", ""], ["D-3", "2'-10\" x 8'-0\"", "WD", "VERIFY WIDTH IN FIELD"]]


@pytest.mark.parametrize("layer", ["DOORS", ""])
def test_the_doors_of_a_vif_type_have_the_width_printed_at_them_or_the_schedules(tmp_path, layer):
    items, _ = _census(tmp_path, VIF_ROWS, {
        FIRST: [("D-3", 30, '30"'), ("D-3", 34, None), ("D-1", 36, '36"')], SECOND: [("D-3", 30, '30"'), ("D-3", 34, None)]}, layer=layer)
    assert not _doubts(items) and not sq.every("p", items)
    (h,) = _split(items)
    assert h["subject"] == "D-3" and h["scheduled_in"] == 34.0
    assert [(w["width_in"], w["count"], w["sheets"]) for w in h["by_width"]] == [(30.0, 2, {"A-101": 1, "A-102": 1})]
    assert "30\" at 2 doors" in h["detail"] and "2'-10\", as scheduled" in h["detail"] and sq.ON_SITE in h["detail"]
    assert "disagree" not in h["detail"].lower() and not h["look"]


def test_the_order_list_shows_a_vif_type_by_width_with_counts(tmp_path):
    items, _ = _census(tmp_path, VIF_ROWS, {FIRST: [("D-3", 30, '30"')] * 3 + [("D-3", 34, None)] * 2})
    ctx = _lines(items, [("D-3", 5), ("D-1", 1)])
    check = ctx.out[0].check
    assert "30\" doors 3" in check and "2'-10\" doors 2" in check and sq.ON_SITE in check
    assert "Sizes by door" not in ctx.out[-1].check
    caveats = plain._UNIT_SAYS.findall(check)
    assert any("30\" doors 3" in c for c in caveats) and sq.ON_SITE in caveats


def test_a_typical_floor_counts_its_vif_doors_once_a_floor(tmp_path):
    items, _ = _census(tmp_path, VIF_ROWS, {TYPICAL: [("D-3", 30, '30"'), ("D-3", 34, None)]})
    assert _split(items)[0]["by_width"][0]["count"] == 3


@pytest.mark.parametrize("over", ["V.I.F.", "VARIES V.I.F."])
def test_the_note_over_the_types_own_drawing_counts(tmp_path, over):
    rows = [r[:3] + [""] for r in TWO_ROWS]
    items, _ = _census(tmp_path, rows, {FIRST: [("D-3", 30, '30"'), ("D-3", 34, None), ("D-2", 36, '36"')]},
                       drawn={"D-1": "3'-0\"", "D-2": "3'-2\"", "D-3": over})
    assert [h["subject"] for h in _split(items)] == ["D-3"]
    assert [q["tag"] for q in sq.every("p", items)] == ["D-2"]


def test_a_note_beside_the_height_or_in_a_title_does_not_count():
    def w(text, x, y, d="ltr"):
        return (text, x, y, x + 6 * len(text), y + 9, d)
    marks = [w("D-1", 100, 300), w("D-2", 300, 300)]
    over = [w("3'-0\"", 95, 100), w("VARIES", 290, 100)]
    assert set(sq.drawn_notes(marks + over, [], ["D-1", "D-2"])) == {"D-2"}
    assert not sq.drawn_notes(marks + [over[0], w("VARIES", 290, 180)], [], ["D-1", "D-2"])       # beside the height
    assert not sq.drawn_notes(marks + [over[0], w("VARIES", 290, 100, "btt")], [], ["D-1", "D-2"])
    # alone on its dimension line it is the width; on the table's own rule it is a cell
    assert set(sq.drawn_notes(marks + [over[1]], [(330, 104, 360, 104)], ["D-1", "D-2"])) == {"D-2"}
    assert not sq.drawn_notes(marks + [over[1]], [(200, 111, 400, 111)], ["D-1", "D-2"])


def test_a_vif_row_with_no_size_gives_its_unmarked_doors_none(tmp_path):
    rows = [["D-1", "3'-0\" x 8'-0\"", "HM", ""], ["D-3", "V.I.F. x 8'-0\"", "WD", ""]]
    items, _ = _census(tmp_path, rows, {FIRST: [("D-3", 30, '30"'), ("D-3", 34, None)]})
    (h,) = _split(items)
    assert h["scheduled_in"] is None and "not given" in h["detail"]
    assert "size not given 1" in sq.split_words(h, 2)


def test_an_unmarked_leaf_clearly_drawn_at_another_width_keeps_the_size_with_a_note(tmp_path):
    """the 36" doors do not say what is left off a leaf a foot shorter (lib.plan_plan_tags._from_drawing), so the note gives
    the leaf as it is drawn: 22", for a door of 24" """
    doors = [("D-3", 24, None), ("D-3", 34, None)] + [("D-1", 36, '36"')] * 3
    items, _ = _census(tmp_path, VIF_ROWS, {FIRST: doors})
    (h,) = _split(items)
    assert not h["by_width"] and [x["sheet"] for x in h["look"]] == ["A-101"]
    assert "drawn about 22\" wide" in h["detail"] and "sheet A-101" in h["detail"] and "listed as 2'-10\"" in h["detail"]


def test_a_width_printed_at_a_leaf_that_is_not_that_wide_is_the_doors_width_only_where_the_note_says_so(tmp_path):
    items, _ = _census(tmp_path, VIF_ROWS, {FIRST: [("D-3", 34, '24"')]})
    (h,) = _split(items)                            # V.I.F.: the printed mark wins, and the drawing's disagreement is said
    assert [(w["width_in"], w["count"]) for w in h["by_width"]] == [(24.0, 1)] and "24\" is printed at it and used" in h["look"][0]["words"]
    items, _ = _census(tmp_path, TWO_ROWS, {FIRST: [("D-3", 34, '24"')]})
    assert not _split(items) and not [d for d in _doubts(items) if d["by_width"]]
    assert any("24\" is printed at it and not used" in str(i.get("detail")) for i in items)


def _width_item(width, n, subject=None, **kw):
    return dict({"kind": ppt.KIND, "class": "width", "kind_of": "door", "counted": True, "mark": None, "count": n, "sheet": "A-101",
                 "levels": ["2"], "width_in": width, "subject": subject or f'{width:g}" doors',
                 "detail": "Schedule and plan disagree: no door of that width"}, **kw)


def _row(mark, width, said="", words=""):
    return {"mark": mark, "width_in": width, "words": words, "family": FAMILY, "sheet": "A-900", "kind": "door", "size_text": said}


def _drawn(n, singles=None, pairs=0, odd=0):
    return {"singles": n if singles is None else singles, "pairs": pairs, "odd": odd}


def test_a_width_tag_is_the_one_type_that_can_have_it_and_never_a_guess():
    rows = [_row("1", 36.0), _row("3", 34.0, words="WIDTH VARIES"), _row("4", None, "V.I.F. X 8'-0\"", "CLOSETS DOUBLE DOOR")]
    read = sq.read_schedules(rows, [], None)
    drawn = {("A-101", 30.0): _drawn(9), ("A-101", 36.0): _drawn(2), ("A-101", 26.0): _drawn(0, pairs=1)}
    items = [_width_item(30.0, 9), _width_item(36.0, 2), _width_item(26.0, 1, 'pair of 26" doors', mark="4")]
    by = {i["subject"]: i for i in sq.settle(items, [], read, rows, "filed", (), drawn)}
    assert by['30" doors']["type_mark"] == "3" and "disagree" not in by['30" doors']["detail"] and sq.ON_SITE in by['30" doors']["detail"]
    assert "type_mark" not in by['36" doors']                      # type 1, or type 3 at 36": not said
    assert by["3"]["by_width"][0]["count"] == 9 and by["4"]["by_width"][0] == {"width_in": 26.0, "leaves": 2, "count": 1, "sheets": {"A-101": 1}}
    two = rows + [_row("5", 32.0, words="WIDTH VARIES")]
    got = sq.settle([_width_item(30.0, 9)], [], sq.read_schedules(two, [], None), two, "filed", (), drawn)
    assert "type_mark" not in got[0]


@pytest.mark.parametrize("width,drawn", [(30.0, None), (30.0, _drawn(9, singles=8)), (18.0, _drawn(9))])
def test_a_width_tag_whose_doors_are_not_proven_single_room_doors_is_no_types(width, drawn):
    rows = [_row("1", 36.0), _row("3", 34.0, words="WIDTH VARIES"), dict(_row("4", None, "V.I.F. X 8'-0\""), pair=True)]
    item = _width_item(width, 9, detail='which row cannot be said. Schedule and plan disagree: this sheet tags 30" doors and no row has it')
    got = sq.settle([item], [], sq.read_schedules(rows, [], None), rows, "filed", (), {("A-101", width): drawn} if drawn else {})
    assert "type_mark" not in got[0] and "disagree" not in got[0]["detail"] and sq.ON_SITE in got[0]["detail"]


def test_a_single_door_at_a_closet_the_schedule_calls_a_double_door_is_no_types():
    rows = [_row("3", 34.0, words="WIDTH VARIES"), _row("4", None, "V.I.F. X 8'-0\"", "HWH CLOSETS DOUBLE DOOR")]
    item = _width_item(30.0, 1, detail="Schedule and plan disagree: the door schedule calls HWH closets double doors")
    got = sq.settle([item], [], sq.read_schedules(rows, [], None), rows, "filed", (), {("A-101", 30.0): _drawn(1)})
    assert "type_mark" not in got[0]


def test_width_tags_are_told_single_or_paired_from_the_drawing(tmp_path, monkeypatch):
    plan = Plan()
    plan.door((200, 200), 30, text="")
    plan.door((600, 200), 36, text="")
    plan.bifold((1000, 200), 24, text="")
    page = plan.read(tmp_path)
    tags = [{"text": t, "x": x, "y": y, "shape": "oval", "layer_kind": "door"}
            for t, x, y in (('30"', 225, 180), ('30"', 625, 180), ('24"', 1030, 170))]
    got = sq.width_tags(page, [], lambda p: (tags, True))
    assert got == {30.0: _drawn(2, odd=1), 24.0: _drawn(0, pairs=1)}


# ── no note: one question a type ───────────────────────────────────────────

ASKED = {FIRST: [("D-2", 36, '36"'), ("D-2", 36, '36"'), ("D-1", 36, '36"')], SECOND: [("D-2", 36, '36"')], TYPICAL: [("D-2", 36, '36"')]}


@pytest.mark.parametrize("layer", ["DOORS", ""])
def test_one_question_a_type_with_both_places_and_the_schedule_suggested(tmp_path, layer):
    items, _ = _census(tmp_path, TWO_ROWS, ASKED, layer=layer)
    (q,) = sq.every("p", items)
    assert q["question"] == ("Door type D-2. The door schedule says 3'-2\" wide. The floor plan says 36\". Which size will you order?")
    assert [(c["text"], c["suggested"]) for c in q["choices"]] == [
        ("3'-2\"", True), ('36"', False), ("The bigger one includes the frame", False), ("Ask the architect", False), ("Not sure", False)]
    sched, plan = q["places"]
    assert sched["sheet"] == "A-900" and sched["box"] and sched["mark_box"] and plan["sheet"].startswith("A-10") and plan["label"]
    assert q["also_line"] == "Also at 3 more places" and {n["sheet"] for n in q["also_notes"]} >= {"Sheet A-102", "Sheet A-104"}
    assert q["count"] == 6                                          # the typical plan stands for three floors
    assert '36" is 3\'-0"' in q["where"]


def test_a_layered_plan_whose_doors_the_count_did_not_read_is_asked_too(tmp_path, monkeypatch):
    real = ppt.page_tags
    monkeypatch.setattr(ppt, "page_tags", lambda p: ([dict(t, layer_kind="door") for t in real(p)[0]], True))
    items, _ = _census(tmp_path, TWO_ROWS, {FIRST: [("D-2", 36, '36"')]})
    assert [q["tag"] for q in sq.every("p", items)] == ["D-2"]


def test_a_pair_beside_single_doors_is_named_and_adds_no_size_to_the_question():
    place = {"box": [1, 1, 9, 9], "label": [2, 2, 3, 3], "tag": None, "near": "", "levels": ["1"], "crowd": 0, "width_in": 36.0, "mark": "D-2"}
    doors = [dict(place, sheet="A-101", leaves=1), dict(place, sheet="A-101", leaves=2, crowd=-1)]
    fact = {"row": _row("D-2", 38.0), "place": {"sheet": "A-900", "box": [1, 1, 2, 2], "mark_box": None}, "remark": None}
    h = dict(sq._doubt(FAMILY, "D-2", fact, 38.0, doors, "filed"), content={"A-900": "a", "A-101": "b"})
    (q,) = sq.every("p", [h])
    assert 'The floor plan says 36". Which' in q["question"] and q["count"] == 1 and not q["also_line"]
    assert 'two 36" leaves' in h["detail"] and h["detail"].endswith("Size to settle: 3'-2\" or 36\"")


def test_doors_printed_as_scheduled_are_not_asked_and_an_answer_leaves_them(tmp_path):
    items, _ = _census(tmp_path, TWO_ROWS, {FIRST: [("D-2", 36, '36"'), ("D-2", 38, '38"'), ("D-2", 38, '38"')]})
    (q,) = sq.every("p", items)
    assert q["count"] == 1 and "At 2 other doors of this type the plan prints 3'-2\"" in q["help"]
    said = _doubts(sq.apply("p", items, _answered(q, "plan")))[0]["detail"]
    assert "at the 1 door where the plan prints another size" in said and "The 2 doors printed 3'-2\" stay so" in said


def test_the_same_printed_width_and_a_rounding_apart_are_no_question(tmp_path):
    rows = [["D-1", "3'-0\" x 8'-0\"", "HM", ""], ["D-2", "2'-11 1/2\" x 8'-0\"", "HM", ""]]
    items, _ = _census(tmp_path, rows, {FIRST: [("D-1", 36, '36"'), ("D-2", 36, '36"')]})
    assert not sq.every("p", items)


def test_a_drawn_leaf_with_no_printed_width_is_no_question(tmp_path):
    items, _ = _census(tmp_path, TWO_ROWS, {FIRST: [("D-2", 30, None), ("D-1", 36, '36"')]})
    assert not _doubts(items) and not sq.every("p", items)


def test_a_vif_note_at_the_height_only_is_still_asked_and_said(tmp_path):
    rows = [TWO_ROWS[0], ["D-2", "3'-2\" x 8'-0\"", "HM", "HEIGHT: VERIFY IN FIELD"]]
    items, _ = _census(tmp_path, rows, {FIRST: [("D-2", 36, '36"')]})
    (q,) = sq.every("p", items)
    assert "VERIFY IN FIELD" in q["help"]


def test_three_door_questions_a_set_of_every_kind_and_an_answered_one_keeps_its_place():
    def q(tag, n, answer=None, track="filed"):
        return {"tag": tag, "count": n, "answer": answer, "track": track}
    asked = [q("a", 9), q("b", 2), q("c", 5, "yes"), q("d", 4), q("e", 1, track="post_co")]
    assert [x["tag"] for x in sq.limit(asked)] == ["a", "c", "d", "e"]


def test_a_question_without_both_places_stays_a_named_line(tmp_path):
    items, _ = _census(tmp_path, TWO_ROWS, ASKED)
    (h,) = _doubts(items)
    assert not sq.every("p", [dict(h, schedule_place=None)]) and not sq.every("p", [dict(h, content={})])
    assert "Size to settle: 3'-2\" or 36\"" in h["detail"] and "Counted once" in h["detail"]


# ── the answer: held while both sheets show what they showed ───────────────

def _answered(q, choice, **kw):
    """The answer as it is stored; "plan" is the button of the first size the plan prints."""
    choice = next(c["value"] for c in q["choices"] if c["value"].startswith("plan:")) if choice == "plan" else choice
    return {q["group_id"]: dict(sq.answer_doc(q, choice), answered_by_name="Ann A", answered_by_role="admin",
                                answered_at="2026-12-23T10:00:00", **kw)}


def test_an_unchanged_drawing_is_never_asked_again_and_a_changed_one_is(tmp_path):
    items, _ = _census(tmp_path, TWO_ROWS, {FIRST: [("D-2", 36, '36"')]})
    (q,) = sq.every("p", items)
    answers = _answered(q, "schedule")
    again, _ = _census(tmp_path, TWO_ROWS, {FIRST: [("D-2", 36, '36"')]})           # the same drawing in a new file
    assert [x["answer"] for x in sq.every("p", again, answers)] == ["yes"]
    changed, _ = _census(tmp_path, TWO_ROWS, {FIRST: [("D-2", 36, '36"'), ("D-1", 36, '36"')]})
    assert [x["answer"] for x in sq.every("p", changed, answers)] == [None]
    size, _ = _census(tmp_path, TWO_ROWS, {FIRST: [("D-2", 34, '34"')]})
    assert [x["answer"] for x in sq.every("p", size, answers)] == [None]
    assert [x["answer"] for x in sq.every("other", again, answers)] == [None]


@pytest.mark.parametrize("choice,said,width", [
    ("schedule", "Size chosen: 3'-2\" wide", 38.0), ("plan", "Size chosen: 36\" (3'-0\") wide", 36.0),
    ("frame", "order the door 3'-0\" wide, 3'-2\" is with its frame", 36.0), ("architect", "Ask the architect: which width is door type D-2?", None)])
def test_the_answer_reaches_the_order_list_the_plain_page_and_the_chat(tmp_path, choice, said, width):
    items, _ = _census(tmp_path, TWO_ROWS, {FIRST: [("D-2", 36, '36"')]})
    (q,) = sq.every("p", items)
    before = _lines(items, [("D-2", 4)]).out[0]
    assert before.qty == 4 and "Size to settle: 3'-2\" or 36\"" in before.check
    after = sq.apply("p", items, _answered(q, choice))
    line = _lines(after, [("D-2", 4)]).out[0]
    assert line.qty == 4 and said in line.check and "Ann A, admin, Dec 23" in line.check
    assert ("Size to settle" in line.check) is (choice == "architect")
    assert any(said in c for c in plain._UNIT_SAYS.findall(line.check))
    assert said in plan_search.render_set_health(after)
    assert _doubts(after)[0]["chosen_in"] == width


def test_not_sure_settles_nothing(tmp_path):
    items, _ = _census(tmp_path, TWO_ROWS, {FIRST: [("D-2", 36, '36"')]})
    (q,) = sq.every("p", items)
    answers = _answered(q, "not_sure")
    assert "Size to settle" in _doubts(sq.apply("p", items, answers))[0]["detail"]
    assert sq.every("p", items, answers)[0]["answer"] == "not_sure" and sq.answer_doc(q, "nonsense") is None


def test_a_size_label_beside_a_window_tag_is_asked_the_same_way():
    label = {"kind": "drawings_disagree_size", "basis": "schedule", "tag": "W2", "track": "filed", "sheet": "A-101", "subject": 'W2 40" x 60"',
             "agreed": "42 in x 60 in", "printed": "40 in x 60 in", "detail": "A-101: window W2 is labelled", "content": {"A-900": "a", "A-101": "b"},
             "places": [{"sheet": "A-101", "box": [1, 2, 3, 4], "role": "flagged"}, {"sheet": "A-900", "box": [5, 6, 7, 8], "role": "reference"}]}
    (q,) = sq.every("p", [label])
    assert q["question"].startswith("Window type W2. The window schedule says 42\" wide. The floor plan says 40\".")
    assert not sq.every("p", [dict(label, printed="42 in x 72 in")])           # the height alone is not this question
    unit = {"kind": "schedule_unit_size", "subject": "W2", "family": "WINDOW SCHEDULE", "detail": "d"}
    got = _doubts(sq.apply("p", [unit, label], {}))
    assert got[0]["family"] == "WINDOW SCHEDULE" and "Size to settle" in got[0]["detail"]


def _lines(items, counts):
    """The takeoff's lines of these types, with the size notes of the real export on them."""
    line = [export.Line(export.DOORS_WINDOWS, FAMILY, export.S._type_name(m), export.BUILDING, "", n, "ea", "set", "A-101", "src", "", "")
            for m, n in counts]
    ctx = export._Ctx([], None, {}, line, [])
    export._size_notes(ctx, items)
    sq.order_lines(ctx, items)
    return ctx


def test_a_mark_with_no_line_of_its_own_never_says_both_none_and_once(tmp_path):
    """The schedule was replaced: the finding is of the old one, and the doors stand under another heading, or under none."""
    items, _ = _census(tmp_path, TWO_ROWS, {FIRST: [("D-2", 36, '36"')]})
    (doubt,) = _doubts(sq.apply("p", items, {}))
    assert "Counted once" in doubt["detail"]
    said = {}
    for where, line in (("none", []), ("other", [export.Line(export.DOORS_WINDOWS, "Door tags", export.S._type_name("D-2"), export.BUILDING, "", 4, "ea", "set", "A-101", "src", "", "")])):
        ctx = export._Ctx([], None, {}, line, [])
        sq.order_lines(ctx, sq.apply("p", items, {}))
        (said[where],) = [ln.reason for ln in ctx.refused]
    # nor does the line of its unread doors say that they are counted by their tags; where they are counted it does
    for line, words in (([], "they are not counted"), ([export.Line(export.DOORS_WINDOWS, "Door tags", export.S._type_name("D-2"), export.BUILDING, "", 4, "ea", "set", "A-101", "src", "", "")],
                                                       "they are counted by their tags")):
        ctx = export._Ctx([], None, {}, line, [export.Line(export.DOORS_WINDOWS, "Door tags whose door could not be read", "D-2", export.FLOOR, "", None, "ea", "set", "A-101", "", "", "",
                                                           "D-2 (2): the doors drawn at these marks could not be read; they are counted by their tags", counted=True)])
        sq.order_lines(ctx, sq.apply("p", items, {}))
        assert words in ctx.refused[0].reason and ctx.refused[0].counted == bool(line)
    assert "no door is counted by this mark" in said["none"] and "ounted once" not in said["none"], said
    assert "its doors are counted under Door tags" in said["other"] and "no door is counted" not in said["other"] and "ounted once" not in said["other"], said
    assert all("3'-2\"" in s and '36"' in s for s in said.values()), said         # the two sizes are said all the same


# ── the reading itself, and the whole order list ───────────────────────────

def _pass(tmp_path, rows, plans):
    from lib import plan_glyph_pass as gp
    pages = [{"sheet_number": "A-900", "sheet_title": "DOOR SCHEDULE", "page_number": 1, "file_id": "f", "file_hash": "h"}]
    held = {"A-900": _schedule_page(tmp_path, rows)}
    for (sheet, title), doors in plans.items():
        pages.append({"sheet_number": sheet, "sheet_title": title, "page_number": 1, "file_id": "f", "file_hash": "h"})
        held[sheet] = _plan_page(tmp_path, doors)
    got = gp.run_pass(pages, lambda p: held[p["sheet_number"]], [], [], opening_schedules=[_schedule(rows)])
    return [dict(r, project_id="p") for r in got["opening_health"]], pages, held


def test_the_drawing_pass_writes_the_doubt_and_the_widths_by_door(tmp_path):
    rows = VIF_ROWS + [TWO_ROWS[1]]
    health, _pages, _held = _pass(tmp_path, rows, {FIRST: [("D-2", 36, '36"'), ("D-3", 30, '30"'), ("D-1", 36, '36"')]})
    assert [h["subject"] for h in _doubts(health)] == ["D-2"] and _doubts(health)[0]["schedule_place"]
    assert [h["subject"] for h in _split(health)] == ["D-3"]


def test_the_whole_order_list_ties_a_width_tag_to_its_type():
    h = {"record_type": "set_health", "kind": ppt.KIND, "class": "width", "kind_of": "door", "counted": True, "mark": "3", "type_mark": "3",
         "count": 9, "sheet": "A-101", "subject": '30"', "width_in": 30.0, "levels": ["2"], "track": "filed",
         "detail": f"type 3 in the door schedule, the one single-door type whose width goes door by door. {sq.ON_SITE}"}
    got = export.build([h])
    lines = [ln for ln in list(got.lines) + list(got.refused) if "(type 3)" in str(ln.tag)]
    assert lines and lines[0].qty == 9 and sq.ON_SITE in f"{lines[0].check} {lines[0].sentence} {lines[0].reason}"


def test_the_server_keeps_what_both_sheets_show():
    src = (Path(sq.__file__).resolve().parent.parent / "server.py").read_text(encoding="utf-8")
    assert "_psq.stamp, health" in src and src.index("_disagree.check") < src.index("_psq.stamp, health")


# ── the picture ────────────────────────────────────────────────────────────

def test_one_picture_holds_both_places(tmp_path):
    import io
    from PIL import Image
    items, held = _census(tmp_path, TWO_ROWS, ASKED)
    (q,) = sq.every("p", items)
    img = Image.open(io.BytesIO(sq.render(held["A-900"], held[q["places"][1]["sheet"]], q))).convert("RGB")
    assert img.size == (sq.PANEL_W, 2 * (sq.PANEL_H + sq.BAND_H) + 10)
    half = img.size[1] // 2
    for part in (img.crop((0, 0, img.size[0], half)), img.crop((0, half, *img.size))):
        assert sum(1 for px in part.getdata() if px == sq._SIZE_COLOUR) > 500


# ── a hundred sets drawn at random: the doors are counted once, whatever is decided about their size ──────────────

@pytest.mark.parametrize("seed", range(12))
def test_no_door_is_lost_or_doubled_by_its_size(tmp_path, seed):
    rnd = random.Random(seed)
    widths = {f"D-{i}": rnd.choice((30, 32, 34, 36, 38)) for i in range(1, 5)}
    vif = {m for m in widths if rnd.random() < 0.4}
    rows = [[m, f"{sq.feet(w)} x 8'-0\"", "HM", "WIDTH VARIES" if m in vif else ""] for m, w in widths.items()]
    doors = [(m, p, f'{p}"' if rnd.random() < 0.6 else None) for m in widths for _ in range(rnd.randint(1, 3))
             for p in [rnd.choice((widths[m], 30, 36))]]
    items, _ = _census(tmp_path, rows, {FIRST: doors})
    other = {m: sum(1 for d in doors if d[0] == m and d[2] and d[1] != widths[m]) for m in widths}
    assert {q["tag"]: q["count"] for q in sq.every("p", items)} == {m: n for m, n in other.items() if n and m not in vif}
    split = {h["subject"]: h for h in _split(items)}
    assert set(split) == vif
    for m in vif:
        assert sum(w["count"] for w in split[m]["by_width"]) == other[m]
        n = sum(1 for d in doors if d[0] == m)
        assert (f"{sq.feet(widths[m])} doors {n - other[m]}" in sq.split_words(split[m], n)) is (n > other[m])


def test_a_size_the_architect_was_asked_about_stays_on_the_list_when_other_types_count_more_doors():
    """After a new reading three other types have more doors: his answer still has its place, and it takes none of theirs."""
    from lib import plan_sheet_check as sc
    size = lambda tag, count, **k: {"kind": "size", "group_id": f"sq-{tag}", "spot_id": f"sq-{tag}", "tag": tag, "count": count, "answer": None, **k}  # noqa: E731
    asked = [size("a", 9), size("b", 8), size("c", 7), size("d", 6), size("e", 1, answer="not_sure", waiting=True)]
    shown, chosen, dropped = sc.within_cap(asked, {}, lambda _g: "filed")
    assert [q["tag"] for q in shown] == ["a", "b", "c", "e"] and [q["tag"] for q in dropped] == ["d"] and len(chosen["filed"]) == 3
