"""THE LEDGER: every width a plan prints within reach of a tagged door, however it is spelled, is that door's width, or part of a
question, or named on the order line with its sheet and why it is not used. None disappears, and the widths of an order line add
up to its own drawing set's count. A note the code cannot place is quoted, and then no size is suggested. Every drawing here is
generated. Run alone: python -m pytest tests/test_every_printed_width_is_accounted_for.py"""
import math
import random
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

fitz = pytest.importorskip("fitz")

import test_a_size_is_asked_only_when_in_doubt as two  # noqa: E402
import test_which_size_will_you_order as base  # noqa: E402
from lib import plan_openings as popen, plan_schedule_any as psa, plan_size_questions as sq, plan_takeoff_export as export  # noqa: E402
from lib import plan_printed_widths as printed, plan_takeoff_plain as plain  # noqa: E402
from test_a_door_is_counted_where_it_is_drawn import PPI, Plan  # noqa: E402

COLS = ("DOOR TYPE", "SIZE", "MATERIAL", "REMARKS")
ONE, FIRST, SECOND, B_FIRST = two.ONE, two.FIRST, two.SECOND, two.B_FIRST
_row, _asked = two._row, two._asked
PAIR = "pair"


class Sheet(Plan):
    """A plan whose doors are single leaves or pairs, each with a mark and whatever is printed round it."""

    def __init__(self):
        super().__init__("DOORS")
        self.n = 0

    def put(self, mark, drawn, texts=(), kind="single", at=None):
        """`texts`: a text at the door's own place, or (text, dx, dy) from the middle of the door."""
        at = at or (220 + 260 * (self.n % 6), 220 + 260 * (self.n // 6))
        self.n += 1
        if kind == PAIR:
            self.bifold(at, drawn, text="")
            mid = (at[0] + drawn * PPI, at[1] + 8)
        else:
            self.door(at, drawn, text="")
            mid = (at[0] + (drawn - 2) * PPI / 2, at[1] + 10)
        for t in [texts] if isinstance(texts, str) else texts:
            text, dx, dy = (t, 0, 0) if isinstance(t, str) else t
            self.text((mid[0] + dx, mid[1] + dy), text)
        if mark:
            self.oval((at[0] + 30, at[1] - 22), mark)
        return self


def _job(tmp_path, schedules, plans, track="filed"):
    """`schedules`: [(name, sheet, columns, rows)]; `plans`: {(sheet, title): Sheet}. Everything the drawing pass stores for the
    set, the counted tags too, as the order list and the questions read it."""
    from lib import plan_glyph_pass as gp
    pages, held, records = [], {}, []
    for name, sheet, cols, rows in schedules:
        records.append({"name": name, "columns": list(cols), "rows": [list(r) for r in rows], "tier": "text_layer", "sheet_number": sheet})
        pages.append({"sheet_number": sheet, "sheet_title": "DOOR SCHEDULE"})
        held[sheet] = base._schedule_page(tmp_path, rows)
    for (sheet, title), plan in plans.items():
        pages.append({"sheet_number": sheet, "sheet_title": title})
        held[sheet] = plan if hasattr(plan, "words") else plan.read(tmp_path)
    pages = [dict(p, _id=f"{track}-{p['sheet_number']}", page_id=f"{track}-{p['sheet_number']}", page_number=1, file_id=f"{track}-{p['sheet_number']}", file_hash=f"{track}-h") for p in pages]
    op = lambda p: held[p["sheet_number"]]                                              # noqa: E731
    got = gp.run_pass(pages, op, [], [], track=track, opening_schedules=records)
    health = sq.stamp([dict(h, track=h.get("track") or track) for h in got["opening_health"]], {(track, p["sheet_number"]): p for p in pages}, op)
    rows = [dict(r, project_id="p", ordinal=i) for i, r in enumerate(got["opening_rows"])]
    for r in rows if track != "filed" else []:      # the set's name, as the upload has it
        r["payload"] = dict(r["payload"], arch=dict(r["payload"]["arch"], drawing_track=track, drawing_track_label="the owner's set"))
    return [dict(h, record_type="set_health", project_id="p") for h in health] + rows + _counted(rows, popen.families(records), track)


def _counted(rows, fams, track):
    """What the database says of the rows when the takeoff is asked for (server._glyph_evidence)."""
    pages, S, out = sorted({str(r["page_id"]) for r in rows}), export.S, []
    asks = [("family", {"family": name, "tags": fam["tags"]}) for name, fam in fams.items()] + [("refusals", {})]
    for kind, kw in asks if rows else []:
        c = S.glyph_census(kind, "p", pages, 0, track=track, scope=S.OPENING, **kw)
        out.append(dict(c, count=sum(S.glyph_in_census(r, c) for r in rows)))
    return out


def _one_type(tmp_path, cell, remark, plan, cols=COLS, printed_row=None):
    """Type D-3 as the schedule gives it, and one plain door of another type beside it."""
    if isinstance(plan, Sheet) and not hasattr(plan, "told"):
        plan.put("D-1", 36, '36"').told = True
    return _job(tmp_path, [(ONE, "A-900", cols, [["D-1", "3'-0\" x 8'-0\"", "HM", ""], printed_row or ["D-3", cell, "WD", remark]])], {FIRST: plan})


def _order(items, mark, count=None):
    """The whole order list, built by the export itself: the lines of one mark."""
    got = export.build([dict(i) for i in items])
    return [ln for ln in list(got.lines) + list(got.refused) if ln.tag == export.S._type_name(mark) and ln.item != "Door tags by width"]


def _words(items, mark):
    return " ".join(f"{ln.check} {ln.reason}" for ln in _order(items, mark))


def _by_door(items, mark):
    return [i for i in items if i.get("kind") == sq.BY_DOOR and i["subject"] == mark]


def _doubts(items):
    return [i for i in items if i.get("kind") == sq.DOUBT]


# ── a V.I.F. type: the printed mark wins over the drawn leaf ───────────────

@pytest.mark.parametrize("text", ['30"', "2'-6\"", "2'6\"", "2' - 6\"", "2'-6\" x 8'-0\"", '30" x 96"', "762 mm", "762MM"])
def test_a_vif_door_with_a_printed_width_has_that_width_whatever_the_leaf_is_drawn_at(tmp_path, text):
    items = _one_type(tmp_path, "2'-10\" x 8'-0\"", "WIDTH V.I.F.", Sheet().put("D-3", 34, text).put("D-3", 34))
    assert not _asked(items)
    (h,) = _by_door(items, "D-3")
    assert [(round(w["width_in"]), w["count"]) for w in h["by_width"]] == [(30, 1)]
    said = _words(items, "D-3")
    assert re.search(r"(30\"|2'-6\"\)?) doors 1", said) and "2'-10\" doors 1" in said, said
    assert re.search(r"the leaf is drawn about 3[234]\" wide", said) and "sheet A-101" in said


@pytest.mark.parametrize("cell", ["V.I.F. x 8'-0\"", "2'-6\" TO 2'-10\" V.I.F. x 8'-0\""])
@pytest.mark.parametrize("text", ['30"', "2'-6\""])
def test_a_vif_row_with_no_one_width_still_gives_the_door_its_mark(tmp_path, cell, text):
    items = _one_type(tmp_path, cell, "", Sheet().put("D-3", 34, text).put("D-3", 34))
    (h,) = _by_door(items, "D-3")
    assert [(w["width_in"], w["count"]) for w in h["by_width"]] == [(30.0, 1)] and "size not given 1" in _words(items, "D-3")


SPELLED = ["6'-0\"", '72"', "(2)36\"", "(2) 36\"", "(2) 3'-0\"", "2-3'-0\"", "PR 3'-0\"", "PAIR 3'-0\"", "PR. 36\"", "3'-0\" PR", "3'-0\"", '36"', "PAIR OF 3'-0\"", "2x3'-0\""]


@pytest.mark.parametrize("text", SPELLED)
@pytest.mark.parametrize("remark", ["PAIR. WIDTH V.I.F.", "PAIR"])
def test_a_pairs_printed_width_is_read_however_it_is_spelled(tmp_path, text, remark):
    items = _one_type(tmp_path, "5'-0\" x 8'-0\"", remark, Sheet().put("D-3", 36, text, PAIR).put("D-3", 30, "", PAIR))
    if "V.I.F." in remark:
        assert not _asked(items)
        (h,) = _by_door(items, "D-3")
        assert [(w["leaves"], w["width_in"], w["count"]) for w in h["by_width"]] == [(2, 36.0, 1)] and "5'-0\" doors 1" in _words(items, "D-3")
        return
    (q,) = _asked(items)
    sizes = [c for c in q["choices"] if "width_in" in c]
    assert q["count"] == 1 and [c["width_in"] for c in sizes] == [60, 72] and sizes[0]["suggested"]
    figure = "6'-0\"" if text == "6'-0\"" else '72"' if text == '72"' else "3'-0\"" if "'" in text else '36"'
    assert figure in q["question"] and figure in q["places"][1]["text"] and q["places"][1]["label"]


@pytest.mark.parametrize("text", ["6'-0\"", "(2)36\"", "PR 3'-0\""])
def test_a_vif_pair_drawn_at_another_width_still_has_the_width_printed_at_it(tmp_path, text):
    items = _one_type(tmp_path, "5'-0\" x 8'-0\"", "PAIR. WIDTH V.I.F.", Sheet().put("D-3", 30, text, PAIR))
    (h,) = _by_door(items, "D-3")
    assert [(w["leaves"], w["width_in"], w["count"]) for w in h["by_width"]] == [(2, 36.0, 1)] and re.search(r"leaves are drawn about (29|30)\" wide each", _words(items, "D-3"))


def test_a_mark_that_may_be_the_next_doors_is_named_and_not_taken(tmp_path):
    """One width stands between two doors, neither of them drawn so, and neither has one of its own."""
    plan = Sheet().put("D-3", 34, "", at=(300, 300)).put("D-1", 36, "", at=(300, 330))
    plan.text((345, 316), '30"')
    items = _one_type(tmp_path, "2'-10\" x 8'-0\"", "WIDTH V.I.F.", plan)
    (h,) = _by_door(items, "D-3")
    said = _words(items, "D-3") + _words(items, "D-1")
    assert not h["by_width"] and '30"' in said and "next door's" in said and "2'-10\" doors 1" in said


def test_one_figure_at_each_of_two_leaves_of_a_single_door_type_is_one_door(tmp_path):
    """Two doors side by side with one mark read look like a pair. A type that is scheduled as a single door stays one."""
    plan = Sheet().put("D-3", 36, '36"').put("D-3", 36, [('36"', -36, 0), ('36"', 36, 0)], PAIR)
    items = _one_type(tmp_path, "3'-2\" x 8'-0\"", "", plan)
    (q,) = _asked(items)
    assert [(w["leaves"], w["width_in"], w["count"]) for w in _doubts(items)[0]["by_width"]] == [(1, 36.0, 2)] and q["count"] == 2
    assert "the drawing seems to show two leaves" in _doubts(items)[0]["detail"] + q["help"]


def test_what_is_printed_at_a_door_that_agrees_with_its_schedule_is_no_note(tmp_path):
    """The schedule's own size once more, both leaves of a pair said as one figure, a tag printed as two words, and a room's
    length beside a door that has its width: none of them disagrees with anything."""
    plan = Sheet().put("D-3", 34, ['34"', ("2'-10\" x 8'-0\"", 0, 14), ("7'-8\"", 0, 26)]).put("D-3", 34, ['34"', ("D", 0, 14), ("3", 0, 23)])
    items = _one_type(tmp_path, "2'-10\" x 8'-0\"", "", plan)
    assert not _doubts(items) and "not used" not in _words(items, "D-3")
    pair = _one_type(tmp_path, "6'-0\" x 8'-0\"", "PAIR", Sheet().put("D-3", 36, ['36"', ("6'-0\"", 0, 14)], PAIR))
    assert not _doubts(pair) and "not used" not in _words(pair, "D-3")


def test_a_closets_depth_where_the_mark_stands_is_not_the_doors_width():
    """The mark was read at a line of the closet, as long as the dimension 1'-10" that is drawn across it. The door's own size is
    printed there too, and it is the schedule's."""
    own = {"leaves": 2, "width_in": 22.0, "whole": False, "text": "1'-10\"", "said": None, "box": [0, 0, 9, 9], "fits": True, "bare": False, "v": 22.0, "dim": True}
    door = {"mark": "D36", "leaves": 2, "own": own, "width_in": None, "text": None, "drawn_in": 22.0, "pair_said": False, "each": False,
            "spare": [{"text": '36" X 84"', "width_in": 18.0, "leaves": 2, "v": 36.0, "why": "untagged", "said": None, "box": [0, 0, 9, 9], "sure": True}]}
    got = sq._its_width(door, {36.0}, False, False)
    assert got["leaves"] * got["width_in"] == 36.0 and "1'-10\"" in got["notes"][0]["figure"] and "not used" in got["notes"][0]["how"]
    marked = sq._its_width(door, {36.0}, True, False)               # V.I.F.: what is printed at the door still wins
    assert marked["width_in"] == 22.0


def test_the_second_word_of_a_tag_is_no_width():
    word = lambda t, x, y: (t, x, y, x + 6.0 * len(t), y + 8.0, "ltr")                  # noqa: E731
    leaf = {"n": 1, "drawn_in": 36.0, "width_in": None, "box": [0, 0, 60, 60], "tags": [{"text": "S24"}], "leaves": [{"a": (0, 0), "b": (60, 0), "len": 60.0}]}
    assert not printed.ledger([leaf], [word("S", 10, 8), word("24", 22, 8)], [], 1.6, wanted=["S24"])[0]["spare"]
    assert [x["text"] for x in printed.ledger([leaf], [word("24", 22, 8)], [], 1.6, wanted=["S24"])[0]["spare"]] == ["24"]


def test_a_text_that_is_not_read_whole_is_no_width():
    """Two texts printed over each other come out as 1'-77: that is not one foot."""
    word = lambda t: [(t, 0.0, 0.0, 30.0, 8.0, "ltr")]                                  # noqa: E731
    assert not printed.marks(word("1'-77")) and not printed.marks(word("3'06"))
    assert [k["v"] for k in printed.marks(word("3'"))] == [36.0] and [k["v"] for k in printed.marks(word("1'-7 7/8\""))] == [19.875]


def test_a_second_width_at_a_door_is_named_with_the_one_that_is_used(tmp_path):
    items = _one_type(tmp_path, "2'-10\" x 8'-0\"", "WIDTH V.I.F.", Sheet().put("D-3", 30, ['30"', ("2'-0\"", 0, 26)]))
    said = _words(items, "D-3")
    assert "30\" doors 1" in said and "2'-0\" is printed near it and not used" in said and "sheet A-101" in said


def test_two_widths_typed_one_under_the_other_are_the_doors_only_where_the_leaf_measures_one(tmp_path):
    """Neither line says which of the two it is. (These sheets draw a leaf 2" short: the one of 32 is 30 long.)"""
    lines = ['30"', ("2'-0\"", 0, 14)]
    said = _words(_one_type(tmp_path, "2'-10\" x 8'-0\"", "WIDTH V.I.F.", Sheet().put("D-3", 32, lines)), "D-3")
    assert "30\" doors 1" in said and "2'-0\" is printed near it and not used" in said, said
    said = _words(_one_type(tmp_path, "2'-10\" x 8'-0\"", "WIDTH V.I.F.", Sheet().put("D-3", 30, lines)), "D-3")
    assert "2'-10\" doors 1 (size to confirm)" in said and '30"' in said and "2'-0\"" in said and all(
        ln.check.count("not used") == 1 for ln in _order(_one_type(tmp_path, "2'-10\" x 8'-0\"", "WIDTH V.I.F.", Sheet().put("D-3", 30, lines)), "D-3")), said      # (once on each line of the type: floor and building)


# ── no note: asked or named, never dropped ─────────────────────────────────

@pytest.mark.parametrize("text", ['30"', "2'-6\"", "2' 6\"", "762 mm", "(2)30\"", "MIN 30\"", "2-6"])
def test_a_width_at_a_leaf_drawn_as_scheduled_is_named_however_it_is_spelled(tmp_path, text):
    items = _one_type(tmp_path, "2'-10\" x 8'-0\"", "", Sheet().put("D-3", 34, text))
    assert not _asked(items)
    said = _words(items, "D-3")
    assert text in said and "not used" in said and "sheet A-101" in said
    assert any(text in c for ln in _order(items, "D-3") for c in plain._UNIT_SAYS.findall(ln.check))


def test_a_type_the_schedule_gives_no_width_has_its_widths_from_the_plan(tmp_path):
    items = _one_type(tmp_path, "SEE PLAN", "", Sheet().put("D-3", 30, '30"').put("D-3", 34, "2'-10\"").put("D-3", 34))
    said = _words(items, "D-3")
    assert not _asked(items) and "30\" doors 1" in said and "2'-10\" doors 1" in said and "size not given 1" in said and "V.I.F." not in said


def test_the_length_of_a_wall_beside_a_door_is_no_doors_width(tmp_path):
    """A dimension line drawn to its own figure measures what it runs along."""
    plan = Sheet().put("D-3", 34, '34"')
    y, x0, x1 = 252.0, 215.0, 215.0 + 60 * PPI
    plan.line((x0, y), (x1, y), door=False)
    for x in (x0, x1):
        plan.line((x - 2, y + 2), (x + 2, y - 2), door=False)
        plan.line((x, y - 5), (x, y + 5), door=False)
    plan.text(((x0 + x1) / 2, y - 5), "5'-0\"")
    for remark in ("", "WIDTH V.I.F."):
        items = _one_type(tmp_path, "2'-10\" x 8'-0\"", remark, plan)
        assert "5'-0\"" not in _words(items, "D-3") and not _asked(items)


def test_a_height_a_depth_and_a_circle_are_no_widths(tmp_path):
    texts = [('34"', 0, 0), ("CLG 8'-0\"", 0, 14), ("5'-0\" DIA", 0, 24), ("24\" DEEP", 0, 34)]
    assert "not used" not in _words(_one_type(tmp_path, "2'-10\" x 8'-0\"", "", Sheet().put("D-3", 34, texts)), "D-3")


# ── a note that cannot be placed ───────────────────────────────────────────

def _noted(tmp_path, cell="2'-10\" x 8'-0\"", remark="", cols=COLS, row=None):
    return _one_type(tmp_path, cell, remark, Sheet().put("D-3", 30, '30"'), cols, row)


@pytest.mark.parametrize("remark", [
    "HOLLOW CORE V.I.F.", "FRAME WIDTH VARIES W/ WALL", "VERIFY THROAT IN FIELD", "EXISTING FRAME TO REMAIN", "MATCH EXG. OPENING", "SEE FIELD CONDITIONS", "NO V.I.F. ON WIDTH",
    "TO SUIT EXISTING CONDITION", "WIDTH AS FOUND ON SITE", "TO BE CONFIRMED", "DOOR T.B.D.", "CHECK W/ OWNER", "WIDTH PER ARCHITECT'S PLAN AT UNIT"])
def test_a_note_that_cannot_be_placed_is_quoted_and_no_size_is_suggested(tmp_path, remark):
    items = _noted(tmp_path, remark=remark)
    (q,) = _asked(items)
    assert remark in q["question"] and q["suggested"] is None and not any(c["suggested"] for c in q["choices"])
    assert "is suggested" not in q["help"].replace("no size is suggested", "") and "no size is suggested" in q["help"]
    assert remark in _words(items, "D-3")
    after = _doubts(two._answer(items, q, "schedule"))[0]
    assert after["chosen_in"] == 34


@pytest.mark.parametrize("cols,row,quote", [
    (("DOOR TYPE", "SIZE", "FRAME", "REMARKS"), ["D-3", "2'-10\" x 8'-0\"", "VERIFY IN FIELD", ""], "VERIFY IN FIELD"),
    (("DOOR TYPE", "WIDTH", "HEIGHT", "MATERIAL", "REMARKS"), ["D-3", "2'-10\" +/-", "8'-0\"", "WD", ""], "2'-10\" +/-"),
    (COLS, ["D-3", "2'-10\"* x 8'-0\"", "WD", ""], "2'-10\"* x 8'-0\""),
    (COLS, ["D-3", "2'-10\" x 8'-0\" V.I.F.", "WD", ""], "2'-10\" x 8'-0\" V.I.F.")])
def test_a_note_in_another_cell_is_quoted_too(tmp_path, cols, row, quote):
    first = ["D-1", "3'-0\" x 8'-0\"", "HM", ""] if "SIZE" in cols else ["D-1", "3'-0\"", "8'-0\"", "HM", ""]
    items = _job(tmp_path, [(ONE, "A-900", cols, [first, row])], {FIRST: Sheet().put("D-3", 30, '30"')})
    (q,) = _asked(items)
    assert quote in q["question"] and q["suggested"] is None


@pytest.mark.parametrize("cell,remark", [
    ("2'-10\" x 8'-0\"", "HEIGHT V.I.F."), ("2'-10\" x V.I.F.", ""), ("2'-10\" x 8'-0\"", "V.I.F. (H)"), ("2'-10\" x 8'-0\"", "VERIFY HEIGHT IN FIELD"), ("2'-10\"W x V.I.F.H", ""),
    ("2'-10\" x 8'-0\"", "SOLID CORE"), ("2'-10\" x 8'-0\"", "20 MIN. RATED, SELF CLOSING")])
def test_a_note_at_the_height_leaves_the_schedules_size_suggested(tmp_path, cell, remark):
    (q,) = _asked(_noted(tmp_path, cell, remark))
    assert q["suggested"] == "schedule" and q["choices"][0]["suggested"] and "with the note" not in q["question"]


@pytest.mark.parametrize("cell,remark", [
    ("2'-10\"W V.I.F. x 8'-0\"H", ""), ("2'-10\" WIDE V.I.F. x 8'-0\" HIGH", ""), ("2-10 V.I.F. x 8-0", ""), ("VARIES BY 8'-0\"", ""), ("V.I.F.W x 8'-0\"H", "")]
    + [("2'-10\" x 8'-0\"", r) for r in (
        "W & H V.I.F.", "V.I.F. (W)", "W V.I.F.", "W. V.I.F.", "V.I.F. (WIDTH)", "SELF CLOSING WIDTH V.I.F.", "WIDTH VARIES BY APARTMENT", "WIDTH VARIES BY UNIT", "VERIFY WIDTH AT JOB SITE",
        "VERIFY WIDTH AT JOBSITE", "WIDTH SUBJECT TO FIELD VERIFICATION", "MATCH EXISTING WIDTH V.I.F.", "VARYING WIDTH", "WIDTH TO BE FIELD DETERMINED", "FIELD VERIFICATION OF WIDTH REQUIRED")])
def test_a_note_at_the_width_settles_the_type_however_it_is_written(tmp_path, cell, remark):
    items = _noted(tmp_path, cell, remark)
    assert not _asked(items)
    (h,) = _by_door(items, "D-3")
    assert '30" at one door' in h["detail"] or '30" at 1 door' in h["detail"]


@pytest.mark.parametrize("words", ["TYPE H V.I.F.", "W/D CLOSET V.I.F.", "MIN CLEAR WIDTH 32\". SWING V.I.F.", "H V.I.F.", "V.I.F. (H)", "WIDTH 3'-2\" (H V.I.F.)", "WIDTH AS SHOWN - H V.I.F.",
                                   "V.I.F. HEIGHT", "WIDTH, HEIGHT V.I.F."])
def test_a_letter_that_is_not_the_width_is_never_read_as_it(words):
    assert not sq.words_say(words)


def test_a_window_label_with_a_note_that_cannot_be_placed_suggests_no_size(tmp_path):
    windows = ("WINDOW SCHEDULE", "A-900", ("WINDOW #", "SIZE", "TYPE", "REMARKS"), [["W1", "3'-0\" x 5'-0\"", "DH", ""], ["W2", "3'-2\" x 8'-0\"", "DH", "MATCH EXISTING OPENING"]])
    items = two._set(tmp_path, [windows], {FIRST: [("D-1", 36, '36"')]}, labels=two._labels("W2", "window", {"A-101": [((36, 96), 5)]}))
    (q,) = _asked(items)
    assert "MATCH EXISTING OPENING" in q["question"] and q["suggested"] is None


# ── two drawing sets, two buildings ────────────────────────────────────────

def _two_sets(tmp_path):
    def plan(marked, plain, d2):
        s = Sheet().put("D-1", 36, '36"')
        for w in marked:
            s.put("D-3", w, f'{w}"')
        for _ in range(plain):
            s.put("D-3", 34)
        for w in d2:
            s.put("D-2", w, f'{w}"')
        return s
    rows = [_row("D-1", 36), _row("D-2", 38), _row("D-3", 34, "WIDTH V.I.F.")]
    filed = _job(tmp_path, [(ONE, "A-900", COLS, rows)], {FIRST: plan([30, 30], 5, [36])})
    bid = _job(tmp_path, [(ONE, "A-900", COLS, rows)], {SECOND: plan([32], 6, [34])}, track="post_co")
    return filed, bid


def test_each_sets_order_line_has_its_own_widths_counts_and_answers(tmp_path):
    filed, bid = _two_sets(tmp_path)
    questions = _asked(filed + bid)
    assert sorted((q["track"], q["tag"], q["count"]) for q in questions) == [("filed", "D-2", 1), ("post_co", "D-2", 1)]
    items = two._answer(filed + bid, next(q for q in questions if q["track"] == "filed"), "schedule")
    got = {}
    for mark in ("D-3", "D-2"):
        for ln in _order(items, mark):
            if ln.scope == export.BUILDING:
                got.setdefault((mark, "filed" if "filed" in ln.set_label else "bid"), []).append((ln.qty, ln.check))
    assert len(got) == 4 and all(len(v) == 1 for v in got.values()), got
    (n, check), = got[("D-3", "filed")]
    assert n == 7 and "30\" doors 2" in check and "2'-10\" doors 5" in check and '32"' not in check and check.count("Sizes by door") == 1
    (n, check), = got[("D-3", "bid")]
    assert n == 7 and "32\" doors 1" in check and "2'-10\" doors 6" in check and '30"' not in check and check.count("Sizes by door") == 1
    (n, check), = got[("D-2", "filed")]
    assert n == 1 and "Size chosen" in check and "to settle" not in check and '34"' not in check
    (n, check), = got[("D-2", "bid")]
    assert n == 1 and "Size chosen" not in check and "Ann A" not in check and "Size to settle" in check and '36"' not in check


def test_two_sets_with_different_counts_each_add_up_to_their_own(tmp_path):
    """The lines as the export writes them: 5 doors in one set, 8 in the other."""
    filed, bid = _two_sets(tmp_path)
    labels = {"filed": "the filed set", "post_co": "the owner's set"}
    lines = [export.Line(export.DOORS_WINDOWS, ONE, "D-3", export.BUILDING, "", n, "ea", labels[t], "A-101", "src", "", "") for t, n in (("filed", 5), ("post_co", 8))]
    ctx = export._Ctx([], None, {}, lines, [])
    sq.order_lines(ctx, [i for i in filed + bid if i.get("record_type") == "set_health"], labels)
    a, b = (ln.check for ln in ctx.out)
    assert "30\" doors 2" in a and "2'-10\" doors 3" in a and '32"' not in a
    assert "32\" doors 1" in b and "2'-10\" doors 7" in b and '30"' not in b


def test_a_finding_whose_set_is_not_known_says_so_in_words(tmp_path):
    filed, bid = _two_sets(tmp_path)
    lost = [{k: v for k, v in i.items() if k != "track"} if i.get("kind") == sq.BY_DOOR else i for i in filed]
    for ln in _order(lost + bid, "D-3"):
        if '30"' in ln.check:
            assert "The drawing set this was read on is not known" in ln.check


def test_a_note_of_one_buildings_schedule_says_that_the_others_has_none(tmp_path):
    a, b = (two.BLDG_A, "A-900", COLS, [_row("D-1", 36), _row("D-2", 38, "WIDTH V.I.F.")]), (two.BLDG_B, "B-900", COLS, [_row("D-1", 36), _row("D-2", 34)])
    items = _job(tmp_path, [a, b], {FIRST: Sheet().put("D-1", 36, '36"').put("D-2", 38), SECOND: Sheet().put("D-2", 30, '30"').put("D-2", 30, '30"')})
    assert not _asked(items)
    for said in (_by_door(items, "D-2")[0]["detail"], _words(items, "D-2")):
        assert "sheet B-900 gives D-2 as 2'-10\" and has no such note" in said and "do not say which building" in said and '30"' in said
    # a plan that names its building is held against that building's schedule alone
    named = _job(tmp_path, [a, b], {("A-101", "BUILDING A 1ST FLOOR PLAN"): Sheet().put("D-2", 30, '30"'), ("B-101", "BUILDING B 1ST FLOOR PLAN"): Sheet().put("D-2", 34, '34"')})
    assert "no such note" not in " ".join(str(i.get("detail")) for i in named)


# ── millimetres, and the day of an answer ──────────────────────────────────

@pytest.mark.parametrize("mm,printed,settled", [("915", '36"', True), ("914", '36"', True), ("910", '36"', True), ("965", '38"', True), ("865", '34"', True), ("900", '36"', False), ("915", '34"', False)])
def test_a_size_turned_from_millimetres_is_no_disagreement(tmp_path, mm, printed, settled):
    cols = ("DOOR TYPE", "SIZE (mm)", "MATERIAL", "REMARKS")
    items = _job(tmp_path, [(ONE, "A-900", cols, [["D-1", f"{mm} x 2100", "HM", ""], ["D-2", "765 x 2100", "HM", ""]])], {FIRST: Sheet().put("D-1", int(printed[:2]), printed)})
    assert ("disagree" in _words(items, "D-1")) is not settled


@pytest.mark.parametrize("at,day", [("2026-12-24T04:48:00+00:00", "Dec 23"), ("2026-12-24T15:00:00+00:00", "Dec 24"), ("2026-07-02T03:30:00+00:00", "Jul 1"), ("2026-12-24T04:48:00", "Dec 23")])
def test_an_answer_has_the_day_it_was_at_the_job(tmp_path, at, day):
    items = _job(tmp_path, [(ONE, "A-900", COLS, [_row("D-1", 36), _row("D-2", 38)])], {FIRST: Sheet().put("D-2", 36, '36"')})
    (q,) = _asked(items)
    answers = {q["group_id"]: dict(sq.answer_doc(q, "schedule"), answered_by_name="Ann A", answered_by_role="admin", answered_at=at)}
    assert f"chosen by Ann A, admin, {day}." in _doubts(sq.apply("p", items, answers))[0]["detail"]
    assert sq.every("p", items, answers)[0]["chosen_by"] == f"Ann A, admin, {day}"
    (saved,) = [dict(a, answered_by="u-1") for a in answers.values()]
    assert sq.already(q, saved, "u-2").startswith(f"Door type D-2 was already saved as 3'-2\" by Ann A, admin, {day}. Your answer was not saved.")
    assert sq.already(q, saved, "u-1").startswith(f"Door type D-2 was already saved as 3'-2\" by you, {day}. ")


# ── plans drawn at random: no printed width disappears, and the widths add up ─────────────────────────────────────

NOTES = {"": 4, "SELF CLOSING": 1, "FINISH VARIES": 1, "HEIGHT V.I.F.": 1, "WIDTH V.I.F.": 4, "V.I.F.": 1, "HOLLOW CORE V.I.F.": 1, "MATCH EXISTING": 1}
AT_WIDTH, NOT_PLACED = {"WIDTH V.I.F.", "V.I.F."}, {"HOLLOW CORE V.I.F.", "MATCH EXISTING"}


def _spell(rnd, width):
    f = sq.feet(width)
    return rnd.choice([f'{width}"', f, f.replace("-", ""), f.replace("-", " "), f"{f} x 8'-0\"", f'{width}" x 96"', f"{round(width * 25.4)} mm", f'MIN {width}"', f"{f} H.M.", f'{width}" WD DR',
                       f"{width // 12}{width % 12}68", f"{width}x80", f"{round(width * 25.4)} x 2100 mm", f"{width // 12} FT {width % 12} IN", f"{f} (W) x 6'-8\" (H)", f"={f}"])


def _spell_pair(rnd, leaf):
    f = sq.feet(leaf)
    return rnd.choice([sq.feet(2 * leaf), f'{2 * leaf}"', f'(2){leaf}"', f"(2) {f}", f"PR {f}", f"{f} PR", f"2-{f}", f"PAIR OF {f}", f'{leaf}"', f, f"2/{f}", f"(2){leaf // 12}{leaf % 12}68" if leaf % 12 < 10 else f"PR {f}",
                       f"{2 * leaf // 12}{2 * leaf % 12}68" if 2 * leaf % 12 < 10 else sq.feet(2 * leaf)])


def _inches_in(text):
    """Every length a sentence holds, in inches, and twice each (a pair's leaf)."""
    got = {psa.inches(m.group(0)) for m in re.finditer(psa._DIM, text)} | {round(int(m) / 25.4) for m in re.findall(r"(\d{3,4}) mm", text)} \
        | {12 * int(a) + int(b) for a, b in re.findall(r"(?<!\d)(\d)(\d|10|11)68\b", text)} | {round(int(m) / 25.4) for m in re.findall(r"(\d{3,4}) x 2100", text)} \
        | {int(m) for m in re.findall(r"\b(\d\d)x80\b", text)} | {12 * int(a) + int(b) for a, b in re.findall(r"(\d+) FT (\d+) IN", text)}
    return {round(v, 1) for v in got if v} | {round(2 * v, 1) for v in got if v}


class Drawn(Sheet):
    """Doors any way round, in walls 4 to 8 inches deep, their widths printed at the leaf or on a dimension line across the doorway."""
    thick = 6.0

    def walls(self, at, deg, gap):
        a = math.radians(deg)
        u, v, h = (math.cos(a), math.sin(a)), (-math.sin(a), math.cos(a)), self.thick * PPI / 2
        for start, away in ((0.0, -1), (gap, 1)):
            end = [(at[0] + u[0] * start + v[0] * s, at[1] + u[1] * start + v[1] * s) for s in (-h, h)]
            far = [(p[0] + away * u[0] * 40, p[1] + away * u[1] * 40) for p in end]
            for p, q in ((end[0], end[1]), (end[0], far[0]), (end[1], far[1])):
                self.page.draw_line(p, q, color=(0, 0, 0), width=1.4)

    def dimension(self, x0, x1, y, text):
        self.line((x0 - 4, y), (x1 + 4, y), door=False)
        for x in (x0, x1):
            self.line((x - 3, y + 3), (x + 3, y - 3), door=False)
            self.line((x, y - 10), (x, y + 10), door=False)
        self.text(((x0 + x1) / 2, y - 5), text)

    def open_pair(self, at, drawn, mark, texts, off):
        """Two leaves that both stand open, the size in the middle of the doorway between them."""
        wide = 2 * drawn * PPI
        for hinge, way in ((at, 1), ((at[0] + wide, at[1]), -1)):
            self.leaf(hinge, (hinge[0], hinge[1] - (drawn - 1) * PPI), 1.9 * way)
            self.swing(hinge, drawn * PPI, -90, way)
        self.walls(at, 0, wide)
        for i, t in enumerate(texts):
            self.text((at[0] + wide / 2, at[1] - off - 11 * i), t)
        self.oval((at[0] + wide / 2, at[1] + self.thick * PPI / 2 + 14), mark)

    def under_the_tag(self, at, drawn, mark, texts, off):
        """The mark stands on the other side of the wall than the leaf, and the width under it."""
        self.leaf(at, (at[0], at[1] - (drawn - 2) * PPI))
        self.swing(at, drawn * PPI, -90, 1)
        self.walls(at, 0, drawn * PPI)
        mid, y = at[0] + drawn * PPI / 2, at[1] + self.thick * PPI / 2 + off
        self.oval((mid, y), mark)
        for i, t in enumerate(texts):
            self.page.insert_text((mid - fitz.get_text_length(t, fontsize=7) / 2, y + 15 + 9 * i), t, fontsize=7)

    def stand(self, rnd, mark, drawn, texts, pair, across):
        at = (230 + 300 * (self.n % 6), 530 + 300 * (self.n // 6))
        self.n += 1
        if not across and rnd.random() < 0.5:
            return self.open_pair(at, drawn, mark, texts, rnd.choice((4, 14, 30))) if pair else self.under_the_tag(at, drawn, mark, texts, rnd.choice((14, 20, 26)))
        if pair:
            wide = 2 * drawn * PPI
            self.bifold(at, drawn, text="")
            self.walls(at, 0, wide)
            if across:
                self.dimension(at[0], at[0] + wide, at[1] - 14, texts[0])
            for i, t in enumerate([] if across else texts):
                self.text((at[0] + wide / 2, at[1] + 8 + 13 * i), t)
            self.oval((at[0] + wide / 2, at[1] - 42), mark)
            return
        turn = -90 if across else rnd.choice((0, 0, 90, 180, -90))
        a, w = math.radians(turn), drawn * PPI
        ux, uy = math.cos(a), math.sin(a)
        self.door(at, drawn, turn=turn, text="")
        if across:
            self.walls(at, 0, w)
            self.dimension(at[0], at[0] + w, at[1] + rnd.choice((16, 24, 34)), texts[0])
            self.oval((at[0] + 30, at[1] - 72), mark)
            return
        self.walls(at, turn + 90, w)
        for i, t in enumerate(texts):               # beside an upright leaf a long text starts at the leaf, and does not run over the mark
            side = max(11, abs(uy) * (fitz.get_text_length(t, fontsize=8) / 2 + 5))
            self.text((at[0] + ux * w / 2 - uy * side, at[1] + uy * w / 2 + ux * 11 + 12 * i), t)
        self.oval((at[0] + ux * w / 2 + uy * 24, at[1] + uy * w / 2 - ux * 24), mark)


def _at_random(rnd, tmp_path, types, rows, track):
    """The plans of one set, and what was printed at each of their doors: [(mark, sheet, inches of the opening, text)]."""
    sheets, printed, count = {FIRST: Drawn(), SECOND: Drawn()}, [], {m: 0 for m in types}
    for where, plan in sheets.items():
        plan.thick = rnd.choice((4.0, 4.875, 6.0, 8.0))
        for m, t in types.items():
            for _ in range(rnd.randint(0, 3)):
                drawn, texts, across = rnd.choice((t["w"], t["w"], 30, 36)), [], rnd.random() < 0.2
                if across or rnd.random() < 0.65:
                    says = drawn if across else rnd.choice((drawn, drawn, 28, 32, 36))
                    full = 2 * says if t["pair"] else says
                    texts.append(rnd.choice((sq.feet(full), f'{full}"')) if across else (_spell_pair if t["pair"] else _spell)(rnd, says))
                    printed.append((m, where[0], full, texts[0]))
                    if not across and rnd.random() < 0.2:
                        more = rnd.choice((24, 28, 40))
                        texts.append(f'{more}"')
                        printed.append((m, where[0], more, texts[1]))
                plan.stand(rnd, m, drawn, texts, t["pair"], across)
                count[m] += 1
    items = _job(tmp_path, [(ONE, "A-900", COLS, rows)], {w: p for w, p in sheets.items() if p.n}, track)
    return items, printed, count


def _known(lines):
    """A count that is not known proves nothing: every type that stands on a plan has its number."""
    return [x for x in lines if x.scope == export.BUILDING and x.qty is not None]


@pytest.mark.parametrize("seed", [*range(48), 532, 567])
def test_no_printed_width_disappears_and_the_widths_of_a_line_add_up(tmp_path, seed):
    rnd = random.Random(seed)
    types, rows = {}, []
    for i in range(1, 5):
        pair, w = rnd.random() < 0.35, rnd.choice((30, 32, 34, 36))
        note = rnd.choice([n for n, k in NOTES.items() for _ in range(k) if not (pair and n == "V.I.F.")])
        full = 2 * w if pair else w
        cell = rnd.choice([f"{sq.feet(full)} x 8'-0\""] * 4 + ["V.I.F. x 8'-0\""] * (note == "WIDTH V.I.F."))
        types[f"D-{i}"] = {"pair": pair, "w": w, "full": full if cell[0] != "V" else None, "note": note}
        rows.append([f"D-{i}", cell, "HM", " ".join(x for x in ("PAIR." if pair else "", note) if x)])
    sets = {}
    for track in ("filed", "post_co") if seed % 4 == 0 else ("filed",):
        (tmp_path / track).mkdir()
        sets[track] = _at_random(rnd, tmp_path / track, types, rows, track)
    items = [i for got, _p, _c in sets.values() for i in got]
    questions = sq.every("p", items)
    assert all(len([q for q in sq.limit(questions) if q["track"] == t]) <= 3 for t in sets)
    some = {q["group_id"]: dict(sq.answer_doc(q, rnd.choice([c["value"] for c in q["choices"]])), answered_by="u", answered_by_name="Ann A", answered_at="2026-12-24T15:00:00+00:00")
            for q in questions if rnd.random() < 0.7}
    for stage in (items, sq.apply("p", items, some)):               # before any answer, and after some
        for track, (_got, printed_, count) in sets.items():
            lines = {m: [x for x in _order(stage, m) if len(sets) == 1 or ("filed" in x.set_label) == (track == "filed")] for m in types}
            asked = {q["tag"]: q for q in questions if q["track"] == track}
            for m, sheet, inches, text in printed_:
                if types[m]["full"] == inches:
                    continue                        # the schedule's own width, printed at the door
                q = asked.get(m) if stage is items else None
                said = " ".join(f"{ln.check} {ln.reason}" for ln in lines[m]) + (f" {q['question']} {q['help']} {q['floor']}" if q else "")
                assert _inches_in(said) & {float(inches), 2.0 * inches}, (rows, m, sheet, text, said)
                assert sheet in said, (m, sheet, text, said)
            for m, t in types.items():
                assert m not in asked or t["note"] not in AT_WIDTH, (m, t)
                assert m not in asked or asked[m]["suggested"] == (None if t["note"] in NOT_PLACED else "schedule"), (m, t)
                assert _known(lines[m]) or not count[m], (m, count[m], lines[m])
                for ln in _known(lines[m]):
                    assert ln.qty == count[m]
                    split = re.search(r"Sizes by door: (.*?)(?:\. |;|$)", ln.check)
                    assert split or t["note"] not in AT_WIDTH, ln.check
                    if split:
                        ns = [int(n) for n in re.findall(r"(?:doors|not given) (\d+)", split.group(1))]
                        assert sum(ns) == count[m], (ln.qty, ln.check)
