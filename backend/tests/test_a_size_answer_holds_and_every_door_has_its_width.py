"""An answer is the size itself, a plan drawn for several floors counts for each of them, an elevation is no floor plan, a note
is read at the side it stands at, and no width a plan prints at a door is dropped without a word. A third look at
lib.plan_size_questions. Every drawing here is generated.
Run alone: python -m pytest tests/test_a_size_answer_holds_and_every_door_has_its_width.py"""
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

fitz = pytest.importorskip("fitz")

import test_a_size_is_asked_only_when_in_doubt as two  # noqa: E402
import test_which_size_will_you_order as base  # noqa: E402
from lib import plan_disagree as pdg, plan_openings as popen, plan_size_questions as sq, plan_takeoff_plain as plain  # noqa: E402

COLS, ONE, FIRST, SECOND = two.COLS, two.ONE, two.FIRST, two.SECOND
_row, _set, _asked, _doubts = two._row, two._set, two._asked, two._doubts
HXW = ("DOOR #", "SIZE (H x W)", "MATERIAL", "REMARKS")


def _by_door(items, mark=None):
    return [i for i in items if i["kind"] == sq.BY_DOOR and (mark is None or i["subject"] == mark)]


def _details(items):
    return " ".join(i["detail"] for i in items if i["kind"] in (sq.DOUBT, sq.BY_DOOR))


# ── an answer is a size, not a place in a list ─────────────────────────────

def _revised(tmp_path, n36, more34):
    """D-2 is 3'-2\"; A-101 prints 36\" at `n36` doors and 34\" at 2, and A-102, which is not pictured, 34\" at `more34`."""
    return _set(tmp_path, [(ONE, "A-900", COLS, [_row("D-1", 36), _row("D-2", 38)])],
                {FIRST: [("D-2", 36, '36"')] * n36 + [("D-2", 34, '34"')] * 2, SECOND: [("D-1", 36, '36"')] + [("D-2", 34, '34"')] * more34})


@pytest.mark.parametrize("text,width", [('36"', 36.0), ('34"', 34.0)])
def test_a_chosen_size_stays_the_size_when_a_sheet_that_is_not_pictured_is_revised(tmp_path, text, width):
    before, after = _revised(tmp_path, 3, 0), _revised(tmp_path, 3, 4)
    (q,), (now,) = _asked(before), _asked(after)
    assert [c["text"] for c in q["choices"]][1:3] == ['36"', '34"'] and [c["text"] for c in now["choices"]][1:3] == ['34"', '36"']
    value = next(c["value"] for c in q["choices"] if c["text"] == text)
    assert next(c["text"] for c in now["choices"] if c["value"] == value) == text
    answers = {q["group_id"]: dict(sq.answer_doc(q, value), answered_by_name="Ann A", answered_at="2026-12-23T10:00:00")}
    assert answers[q["group_id"]]["said"] == text and answers[q["group_id"]]["width_in"] == width
    for items in (before, after):
        said = [h for h in _doubts(sq.apply("p", items, answers)) if "Size chosen" in h["detail"]]
        assert all(f"Size chosen: {text} " in h["detail"] and h["chosen_in"] == width for h in said) and (said or items is after)
    # the screen that was loaded before the revision sends the size its button showed
    assert sq.answer_doc(now, value)["said"] == text


def test_an_answer_that_is_no_size_of_the_question_is_asked_again_and_settles_nothing(tmp_path):
    items = _revised(tmp_path, 3, 0)
    (q,) = _asked(items)
    old = {q["group_id"]: {"choice": "plan1", "answer": "yes", "said": '34"', "shown": q["shown"], "answered_by_name": "Ann A"}}
    (again,) = sq.every("p", items, old)
    assert again["answer"] is None and again["picked"] is None and not again["chosen"]
    assert "Size to settle" in _doubts(sq.apply("p", items, old))[0]["detail"] and sq.answer_doc(q, "plan1") is None


@pytest.mark.parametrize("seed", range(6))
def test_whatever_the_counts_a_button_is_one_size(seed):
    rnd = random.Random(seed)
    widths = rnd.sample([28, 30, 32, 34, 36, 40], 3)
    first = two._doubt([two._place(w) for w in widths for _ in range(rnd.randint(1, 5))])
    later = two._doubt([two._place(w) for w in widths for _ in range(rnd.randint(1, 5))])
    says = [{c["value"]: c["text"] for c in _asked([h])[0]["choices"]} for h in (first, later)]
    assert says[0] == says[1] and len(says[0]) == 6


# ── a plan drawn for several floors, and a sheet that is no floor plan ─────

WCOLS = ("WINDOW #", "SIZE", "MATERIAL", "REMARKS")
TYPICAL = ("A-104", "4TH, 5TH, 6TH FLOOR PLAN")
FRONT, UNIT = ("A-301", "FRONT ELEVATION"), ("A-401", "ENLARGED APARTMENT PLANS")


def _windows(tmp_path, remark, sheets, floors=None, dot=""):
    """A window schedule (W2 is 42\" x 60\") and sheets that label W2: {(sheet, title): [(size, how many)]}."""
    def page(labels, table=()):
        doc = fitz.open()
        p = doc.new_page(width=1400, height=900)
        for i, r in enumerate(table):
            for x, cell in zip((80, 200, 420, 640), r):
                p.insert_text((x, 480 + 24 * i), cell, fontsize=9)
        at = 0
        for size, n in labels:
            for _ in range(n):
                x, y = 100 + 130 * (at % 9), 100 + 60 * (at // 9)
                p.insert_text((x, y), "W2", fontsize=9)
                p.insert_text((x, y + 12), size, fontsize=9)
                at += 1
        got = base._open(doc, tmp_path)
        got.close = lambda: None
        return got
    rows = [["W1", "3'-0\" x 5'-0\"", "DH", ""], ["W2", "3'-6\" x 5'-0\"", "DH", remark]]
    rec = {"name": "WINDOW SCHEDULE", "columns": list(WCOLS), "rows": rows, "tier": "text_layer", "sheet_number": f"A-900{dot}", "read_from": [f"A-900{dot}"]}
    pages, held = [], {}
    for (s, t), labels in {("A-900", "WINDOW SCHEDULE"): [('42" x 60"', 1)], **sheets}.items():
        held[s + dot] = page(labels, rows if s == "A-900" else ())
        pages.append({"sheet_number": s + dot, "sheet_title": t, "page_number": 1, "file_id": s, "raw_text": 'W2 42" x 60"'})
    op = lambda p: held[p["sheet_number"]]                                              # noqa: E731
    plans = [{"arch_p": p} for p in pages if "FLOOR PLAN" in p["sheet_title"]]
    items = sq.census(plans, op, [rec], popen.families([rec]), pages=pages) + pdg.check([("filed", pages)], op, [rec], [rec])
    items.append({"kind": "schedule_unit_size", "subject": "W2", "family": "WINDOW SCHEDULE", "detail": "d"})
    items = [dict(i, record_type="set_health", project_id="p") for i in items]
    return sq.stamp(items, {("filed", p["sheet_number"]): p for p in pages}, op, *([floors] if floors else []))


def test_labels_on_a_plan_of_three_floors_are_the_windows_of_three_floors(tmp_path):
    (q,) = _asked(_windows(tmp_path, "", {TYPICAL: [('36" x 60"', 5)]}))
    assert q["count"] == 15 and "15 windows" in q["where"] and q["also_line"] == "Also at 4 more places"
    vif = _windows(tmp_path, "WIDTH V.I.F.", {TYPICAL: [('36" x 60"', 5)]})
    (h,) = _by_door(vif, "W2")
    assert "36\" at 15 windows" in h["detail"] and sq.split_words(h, 15) == "Sizes by door: 36\" windows 15 (A-104: 15)".replace("by door", "by window")


def test_the_floors_the_count_itself_used_are_the_ones_a_label_stands_for(tmp_path):
    (q,) = _asked(_windows(tmp_path, "", {TYPICAL: [('36" x 60"', 5)]}, {"filed": {"A-104": 2}}))
    assert q["count"] == 10
    # one sheet, one drawing for each floor: a window stands on one of them
    pages = [{"sheet_number": f"A-104 [level {n}]", "sheet_title": "x", "viewport_bbox": [0, 0, 1, 1], "sheet_reading": {"level": n, "levels": ["4", "5"]}} for n in "45"]
    pages += [{"sheet_number": "A-106.00", "sheet_title": "TYPICAL FLOOR PLAN", "typical_levels": ["6", "7", "8"]}, {"sheet_number": "A-101", "sheet_title": "1ST FLOOR PLAN"}]
    assert sq.plan_floors([{"arch_p": p} for p in pages]) == {"A-104": 1, "A-106": 3, "A-101": 1}


def test_every_vif_door_a_label_marks_has_its_own_width(tmp_path):
    labels = two._labels("D-3", "door", {"A-104": [((30, 96), 4)]}, schedule=(34, 96))
    items = _set(tmp_path, [(ONE, "A-900", COLS, [_row("D-1", 36), _row("D-3", 34, "WIDTH V.I.F.")])],
                 {TYPICAL: [("D-3", 30, None)] * 4}, labels=[{k: v for k, v in i.items() if k != "content"} for i in labels])
    (h,) = _by_door(items, "D-3")
    assert sq.split_words(h, 12) == "Sizes by door: 30\" doors 12 (A-104: 12)" and not h["look"] and "Look at" not in h["detail"]


def test_an_elevation_is_never_called_the_floor_plan_and_is_named(tmp_path):
    items = _windows(tmp_path, "", {FIRST: [('42" x 60"', 3)], FRONT: [('36" x 60"', 9)]})
    assert not _asked(items)
    (h,) = _doubts(sq.apply("p", items, {}))
    assert h["family"] == "WINDOW SCHEDULE" and "A-301 (FRONT ELEVATION)" in h["detail"] and '36"' in h["detail"] and "The floor plan says" not in h["detail"]
    assert any("A-301" in c for c in plain._UNIT_SAYS.findall(h["detail"]))


def test_one_window_on_the_plan_and_on_its_elevation_is_one_window(tmp_path):
    items = _windows(tmp_path, "", {FRONT: [('36" x 60"', 4)], FIRST: [('36" x 60"', 4)]})
    (q,) = _asked(items)
    assert q["count"] == 4 and q["places"][1]["sheet"] == "A-101" and q["places"][1]["box"] and "A-301" not in q["floor"] + q["alt"] + q["architect_line"]
    (h,) = _by_door(_windows(tmp_path, "WIDTH V.I.F.", {FIRST: [('36" x 60"', 4)], FRONT: [('36" x 60"', 4)]}), "W2")
    assert [(w["width_in"], w["count"]) for w in h["by_width"]] == [(36.0, 4)]


def test_a_vif_type_labelled_only_on_an_elevation_says_where_and_counts_nothing_from_it(tmp_path):
    (h,) = _by_door(_windows(tmp_path, "WIDTH V.I.F.", {FIRST: [('42" x 60"', 4)], FRONT: [('36" x 60"', 4)]}), "W2")
    assert not h["by_width"] and "A-301 (FRONT ELEVATION)" in h["detail"] and "A-301" in sq.split_words(h, 4)


def test_an_enlarged_plan_is_asked_about_as_a_plan_and_its_labels_are_places_not_windows(tmp_path):
    (q,) = _asked(_windows(tmp_path, "", {FIRST: [('42" x 60"', 1)], UNIT: [('36" x 60"', 3)]}))
    assert "The plan says 36\"." in q["question"] and "floor plan" not in (q["question"] + q["alt"]).lower() and "3 windows" not in q["where"]
    assert q["places"][1]["name"] == "Plan" and "Printed at 3 places" in q["where"]


def test_a_sheet_numbered_with_a_revision_ending_is_asked_about_too(tmp_path):
    (q,) = _asked(_windows(tmp_path, "", {TYPICAL: [('36" x 60"', 5)]}, dot=".00"))
    assert q["count"] == 15 and [p["sheet"] for p in q["places"]] == ["A-900.00", "A-104.00"]


# ── a table that gives the height first ────────────────────────────────────

def _hxw(tmp_path, size, doors, cols=HXW):
    return _set(tmp_path, [(ONE, "A-900", cols, [["D-1", "8'-0\" x 3'-0\"", "HM", ""], ["D-2", size, "HM", ""]])], {FIRST: doors})


def test_a_note_at_the_height_of_a_height_first_table_is_not_the_widths(tmp_path):
    items = _hxw(tmp_path, "V.I.F. x 3'-2\"", [("D-2", 36, '36"')] * 5)
    (q,) = _asked(items)
    assert q["count"] == 5 and not _by_door(items)


@pytest.mark.parametrize("size,rest", [("8'-0\" x 2'-10\" V.I.F.", "2'-10\", as scheduled"), ("8'-0\" x V.I.F.", "not given")])
def test_a_note_at_the_width_of_a_height_first_table_is_read(tmp_path, size, rest):
    items = _hxw(tmp_path, size, [("D-2", 30, '30"')] * 2 + [("D-2", 34, None)])
    (h,) = _by_door(items, "D-2")
    assert not _asked(items) and '30" at 2 doors' in h["detail"] and rest in h["detail"]


def test_the_size_of_a_height_first_table_is_boxed_in_the_picture(tmp_path):
    (q,) = _asked(_hxw(tmp_path, "8'-0\" x 3'-2\"", [("D-2", 36, '36"')]))
    assert q["places"][0]["box"]


# ── one mark at two leaves, and a schedule that lists a single door ────────

def _pair_facts(monkeypatch, marks, leaves=2, printed=36.0):
    from types import SimpleNamespace
    from lib import plan_tag_symbols as pts
    tag = {"text": "D-4", "x": 50.0, "y": 50.0}
    door = {"tags": [tag, dict(tag, x=90.0)][:marks], "n": leaves, "width_in": printed, "drawn_in": 36.0, "box": (40, 40, 100, 60), "centre": (70, 50)}
    one = dict(door, n=1, tags=[dict(tag, x=300.0)], box=(290, 40, 330, 60), centre=(310, 50))
    words = [("D-4", 45, 45, 55, 55, 0), ('36"', 60, 45, 70, 55, 0), ('36"', 305, 45, 315, 55, 0), ("BATH", 60, 70, 80, 78, 0)]
    monkeypatch.setattr(pts, "word_frame", lambda page: (words, ""))
    return lambda row: sq.page_facts(SimpleNamespace(size_doors=[door, one]), "A-101", ["4", "5", "6"], [row], ["D-4"], lambda p: ([], None))


def _settled(facts, row):
    read = {(ONE, "D-4"): {"vif": False, "remark": None, "place": {"sheet": "A-900", "box": [1, 1, 2, 2], "mark_box": None}, "row": row, "all": [row], "could": [row["width_in"]]}}
    return [dict(i, content={"A-900": "a", "A-101": "b"}) for i in sq.settle([], facts(row), read, [row], "filed")]


def _single(width, words="", pair=False):
    return {"mark": "D-4", "kind": "door", "family": ONE, "sheet": "A-900", "width_in": float(width), "height_in": 96.0, "size_text": "",
            "width_said": "", "height_said": "", "in_inches": True, "words": words, "pair": pair}


def test_one_mark_at_two_leaves_of_a_single_door_type_is_one_door_and_a_place_to_check(monkeypatch):
    items = _settled(_pair_facts(monkeypatch, 1), _single(38))
    (q,) = _asked(items)
    assert q["count"] == 6 and [c["text"] for c in q["choices"]][:2] == ['38"', '36"']
    assert "two 36\" leaves" not in q["question"] + q["help"] and "not about" not in q["help"]
    before, after = _doubts(items)[0]["detail"], _doubts(two._answer(items, q, "schedule"))[0]["detail"]
    for text in (before, after):
        assert "Look at one on sheet A-101 near BATH" in text and "one mark, and the drawing seems to show two leaves" in text
    assert "to settle" not in after and "Size chosen: 38\"" in after


def test_a_width_printed_for_two_leaves_stays_a_pair(monkeypatch):
    facts = _pair_facts(monkeypatch, 1)
    got = [dict(f, pair_said=True) if f["leaves"] == 2 else f for f in facts(_single(38))]
    (h,) = _doubts(_settled(lambda row: got, _single(38)))
    assert 'two 36" leaves' in h["detail"] and "seems to show" not in h["detail"]


def test_a_place_to_check_never_hides_a_size_label(monkeypatch):
    look = _settled(_pair_facts(monkeypatch, 1), _single(36))
    labels = two._labels("D-4", "door", {"A-101": [((32, 96), 3)]}, schedule=(36, 96))
    assert [(q["tag"], q["count"]) for q in _asked(look + labels)] == [("D-4", 3)]


def test_a_type_the_schedule_gives_as_a_pair_keeps_its_two_leaves(monkeypatch):
    for row in (_single(64), _single(32, "PAIR", True)):
        (h,) = _doubts(_settled(_pair_facts(monkeypatch, 1), row))
        assert 'two 36" leaves' in h["detail"] and "seems to show" not in h["detail"]


def test_two_leaves_whose_size_is_the_schedules_leave_nothing_to_settle_but_the_look(monkeypatch):
    items = _settled(_pair_facts(monkeypatch, 1), _single(36))
    (h,) = _doubts(items)
    assert not _asked(items) and "to settle" not in h["detail"] and "disagree" not in h["detail"] and "Look at one on sheet A-101" in h["detail"]


# ── a range is no one size ─────────────────────────────────────────────────

@pytest.mark.parametrize("cell,quote", [
    ("VARIES 2'-6\" TO 2'-10\" x 8'-0\"", "2'-6\" TO 2'-10\""), ("2'-6\" TO 2'-10\" V.I.F. x 8'-0\"", "2'-6\" TO 2'-10\""), ("2'-6\" / 2'-10\" V.I.F. x 8'-0\"", "2'-6\" / 2'-10\"")])
def test_a_range_gives_no_door_a_size_and_is_quoted(tmp_path, cell, quote):
    items = _set(tmp_path, [(ONE, "A-900", COLS, [_row("D-1", 36), ["D-3", cell, "WD", ""]])], {FIRST: [("D-3", 32, '32"'), ("D-3", 34, None), ("D-3", 34, None)]})
    (h,) = _by_door(items, "D-3")
    assert h["scheduled_in"] is None and "is not given" in h["detail"] and quote in h["detail"] and "as scheduled" not in h["detail"]
    assert f"size not given 2 (the schedule says {quote})" in sq.split_words(h, 3)


@pytest.mark.parametrize("cell,width", [
    ("2'-10\" +/- V.I.F. x 8'-0\"", 34), ("2'-10\" +/- 1\" V.I.F. x 8'-0\"", 34), ("2'-10\" (34\") V.I.F. x 8'-0\"", 34), ("MAX 2'-10\" V.I.F. x 8'-0\"", 34),
    ("2'-6\" OR 2'-10\" V.I.F. x 8'-0\"", None), ("V.I.F. x 8'-0\"", None), ("3068 V.I.F.", 36)])
def test_the_one_size_a_noted_cell_states(cell, width):
    assert sq.stated_width({"size_text": cell, "width_said": "", "width_in": None, "heads": {"size": "SIZE"}}) == width


# ── the wordings of the note ───────────────────────────────────────────────

@pytest.mark.parametrize("words", [
    "SIZE V.I.F.", "SIZE VARIES", "VERIFY SIZE IN FIELD", "DOOR SIZE VARIES, V.I.F.", "V.I.F. ALL DIMENSIONS", "VERIFY EXACT WIDTH IN FIELD", "BATHROOM DOOR WIDTH VARIES",
    "HEIGHT VARIES WIDTH V.I.F.", "DOOR WIDTH VARIES AT EACH APARTMENT", "WIDTH VARIES AT BATHROOMS", "BEDROOM & BATHROOM DOORS: WIDTH V.I.F.", "VERIFY SIZES ON SITE"])
def test_the_size_of_a_door_includes_its_width(words):
    assert sq.words_say(words)


@pytest.mark.parametrize("words", [
    "HEIGHT V.I.F. WIDTH AS SHOWN", "FRAME SIZE V.I.F.", "GLASS SIZE VARIES", "VERIFY ROUGH OPENING SIZE IN FIELD", "CORRIDOR WIDTH VARIES", "VERIFY CORRIDOR WIDTH AT DOOR", "CLOSET WIDTH V.I.F.",
    "SIZE AS SCHEDULED", "SIZE NOT TO VARY", "DO NOT VERIFY SIZE IN FIELD", "UNDERCUT SIZE VARIES", "HEIGHT SIZE VARIES", "WIDTH VARIES HEIGHT 8'-0\" FRAME"])
def test_a_size_of_something_else_is_no_note_at_the_door(words):
    assert not sq.words_say(words)


def _one(tmp_path, cols, row, printed='30"'):
    first = {"SIZE (mm)": "900 x 2100"}.get(cols[1], "3'-0\" x 8'-0\"" if "HEIGHT" not in cols else "3'-0\"")
    return _set(tmp_path, [(ONE, "A-900", cols, [["D-1", first] + (["8'-0\""] if "HEIGHT" in cols else []) + ["HM", ""], row])],
                {FIRST: [("D-3", 30, printed), ("D-3", 34, None)]})


@pytest.mark.parametrize("cols,row", [
    (COLS, ["D-3", "2'-10\" x 8'-0\"", "WD", "V.I.F."]), (COLS, ["D-3", "2'-10\" x 8'-0\"", "WD", "VERIFY IN FIELD"]), (COLS, ["D-3", "2'-10\" x 8'-0\"", "WD", "SIZE V.I.F."]),
    (("DOOR #", "SIZE (V.I.F.)", "TYPE", "REMARKS"), ["D-3", "2'-10\" x 8'-0\"", "WD", ""]),
    (("DOOR #", "WIDTH (V.I.F.)", "HEIGHT", "TYPE", "REMARKS"), ["D-3", "2'-10\"", "8'-0\"", "WD", ""]),
    (("DOOR #", "SIZE (W x H) V.I.F.", "TYPE", "REMARKS"), ["D-3", "2'-10\" x 8'-0\"", "WD", ""])])
def test_a_note_over_the_column_or_alone_in_the_remarks_is_the_types(tmp_path, cols, row):
    items = _one(tmp_path, cols, row)
    (h,) = _by_door(items, "D-3")
    assert not _asked(items) and '30" at 1 door' in h["detail"] and "2'-10\", as scheduled" in h["detail"]


@pytest.mark.parametrize("cols,row", [
    (("DOOR #", "WIDTH", "HEIGHT", "TYPE", "REMARKS"), ["D-3", "2'-10\"", "V.I.F.", "WD", ""]),
    (("DOOR #", "SIZE", "TYPE", "REMARKS"), ["D-3", "2'-10\" x 8'-0\"", "WD", "HEIGHT V.I.F."]),
    (("DOOR #", "SIZE", "FINISH", "REMARKS"), ["D-3", "2'-10\" x 8'-0\"", "VARIES", ""]),
    (("DOOR #", "SIZE", "HARDWARE", "REMARKS"), ["D-3", "2'-10\" x 8'-0\"", "V.I.F.", ""]),
    (("DOOR #", "SIZE (HEIGHT V.I.F.)", "TYPE", "REMARKS"), ["D-3", "2'-10\" x 8'-0\"", "WD", ""])])
def test_a_note_at_the_height_or_at_another_column_is_not(tmp_path, cols, row):
    items = _one(tmp_path, cols, row)
    assert [q["tag"] for q in _asked(items)] == ["D-3"] and not _by_door(items, "D-3")


def test_a_remark_whose_note_cannot_be_placed_is_quoted_as_just_that(tmp_path):
    (q,) = _asked(_one(tmp_path, COLS, ["D-3", "2'-10\" x 8'-0\"", "WD", "HOLLOW CORE V.I.F."]))
    assert "V.I.F." in q["help"] and "not at its width" not in q["help"] and "does not say" in q["help"]


def test_a_metric_width_with_the_note_is_read(tmp_path):
    items = _one(tmp_path, ("DOOR #", "SIZE (mm)", "TYPE", "REMARKS"), ["D-3", "865 V.I.F. x 2100", "WD", ""])
    (h,) = _by_door(items, "D-3")
    assert '30" at 1 door' in h["detail"] and "865 mm (about 2'-10\"), as scheduled" in h["detail"]


# ── a printed width is never dropped without a word ────────────────────────

def test_a_width_printed_at_a_leaf_drawn_as_scheduled_is_named(tmp_path):
    items = _set(tmp_path, [(ONE, "A-900", COLS, [_row("D-1", 36), _row("D-2", 38)])], {FIRST: [("D-2", 38, '32"')] * 4 + [("D-1", 36, '36"')]})
    assert not _asked(items)
    (h,) = _doubts(items)
    assert '32"' in h["detail"] and "Look at" in h["detail"] and "sheet A-101" in h["detail"] and "3'-2\"" in h["detail"] and "to settle" not in h["detail"]
    line = base._lines(items, [("D-2", 4)]).out[0]
    assert '32"' in line.check and any('32"' in c for c in plain._UNIT_SAYS.findall(line.check))


def test_the_look_stays_beside_a_question_and_after_its_answer(tmp_path):
    items = _set(tmp_path, [(ONE, "A-900", COLS, [_row("D-1", 36), _row("D-2", 38)])], {FIRST: [("D-2", 36, '36"')] * 2 + [("D-2", 38, '32"')]})
    (q,) = _asked(items)
    assert q["count"] == 2 and "32\"" in _doubts(items)[0]["detail"]
    after = _doubts(two._answer(items, q, "schedule"))[0]["detail"]
    assert "Size chosen: 3'-2\"" in after and '32"' in after and ";" not in after


@pytest.mark.parametrize("printed", ['38"', '10"'])
def test_a_text_that_agrees_or_is_no_doors_width_is_not_named(tmp_path, printed):
    items = _set(tmp_path, [(ONE, "A-900", COLS, [_row("D-1", 36), _row("D-2", 38)])], {FIRST: [("D-2", 32, printed)] * 2})
    assert not _details(items)
