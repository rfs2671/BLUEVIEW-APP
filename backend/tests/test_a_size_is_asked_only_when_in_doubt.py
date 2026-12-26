"""Which size is in doubt, which is not, and which doors an answer is about. A second look at lib.plan_size_questions: notes
that belong to a height or to the frame, one mark in two schedules, size labels, schedules drawn as elevations, tables with
a row for every door, metric figures, and answers. Every drawing here is generated.
Run alone: python -m pytest tests/test_a_size_is_asked_only_when_in_doubt.py"""
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

fitz = pytest.importorskip("fitz")

import test_which_size_will_you_order as base  # noqa: E402
from lib import plan_disagree as pdg, plan_openings as popen, plan_size_questions as sq  # noqa: E402

COLS = ("DOOR #", "SIZE", "TYPE", "REMARKS")
ONE = "DOOR SCHEDULE"
FIRST, SECOND, B_FIRST = ("A-101", "1ST FLOOR PLAN"), ("A-102", "2ND FLOOR PLAN"), ("B-101", "1ST FLOOR PLAN")


def _row(mark, width, remark=""):
    return [mark, f"{sq.feet(width)} x 8'-0\"", "HM", remark]


def _set(tmp_path, schedules, plans, pages_of=None, labels=None):
    """`schedules`: [(name, sheet, columns, rows)] or a stored record; `plans`: {(sheet, title): doors}."""
    pages, held, records = [], {}, []
    for s in schedules:
        if isinstance(s, dict):
            records.append(s)
            sheet, rows = s["sheet_number"], []
        else:
            name, sheet, cols, rows = s
            records.append({"name": name, "columns": list(cols), "rows": [list(r) for r in rows], "tier": "text_layer", "sheet_number": sheet})
        if sheet not in held:
            pages.append({"sheet_number": sheet, "sheet_title": "DOOR SCHEDULE", "page_number": 1})
            held[sheet] = (pages_of or {}).get(sheet) or base._schedule_page(tmp_path, rows)
    for (sheet, title), doors in plans.items():
        pages.append({"sheet_number": sheet, "sheet_title": title, "page_number": 1})
        held[sheet] = base._plan_page(tmp_path, doors)
    op = lambda p: held[p["sheet_number"]]                                              # noqa: E731
    items = sq.census([{"arch_p": p} for p in pages if p["sheet_title"] != "DOOR SCHEDULE"], op, records, popen.families(records), pages=pages)
    items = [dict(i, record_type="set_health", project_id="p") for i in items + list(labels or [])]
    return sq.stamp(items, {("filed", p["sheet_number"]): p for p in pages}, op)


def _asked(items):
    return sq.limit(sq.every("p", items))


def _answer(items, q, choice):
    return sq.apply("p", items, base._answered(q, choice))


def _doubts(items):
    return [i for i in items if i["kind"] == sq.DOUBT]


def _vif(items):
    return sorted(i["subject"] for i in items if i["kind"] == sq.BY_DOOR and not i.get("schedules"))


# ── a note that is the height's, or the frame's ────────────────────────────

THREE = [_row("D-1", 36), _row("D-2", 38), _row("D-3", 34)]
PLAN_36 = {FIRST: [("D-2", 36, '36"')] * 2 + [("D-1", 36, '36"')]}


def _elevations(tmp_path, over, beside, rail=False, rows=THREE):
    """The table, and each type's elevation: `over` it (its width) and level `beside` it (its height)."""
    doc = fitz.open()
    page = doc.new_page(width=1400, height=900)
    for n, r in enumerate(rows):
        for x, cell in zip((80, 200, 420, 640), r):
            page.insert_text((x, 480 + 24 * n), cell, fontsize=9)
    for i, r in enumerate(rows):
        mark, x = r[0], 160 + 200 * i
        page.draw_rect(fitz.Rect(x - 30, 100, x + 30, 260))
        page.draw_line((x + 40, 100), (x + 40, 260))
        if rail:
            page.draw_line((x - 26, 180), (x + 30, 180))
        if over.get(mark):
            page.insert_text((x - fitz.get_text_length(over[mark], fontsize=9) / 2, 88), over[mark], fontsize=9)
        if beside.get(mark):
            page.insert_text((x + 44, 183), beside[mark], fontsize=9)
        page.insert_text((x - 8, 290), mark, fontsize=9)
    return base._open(doc, tmp_path)


WIDTHS = {"D-1": "3'-0\"", "D-2": "3'-2\"", "D-3": "2'-10\""}
NOTE = "V.I.F."
HIGH = {"D-1": "8'-0\"", "D-2": NOTE, "D-3": "8'-0\""}


@pytest.mark.parametrize("over,beside,rail", [
    (WIDTHS, HIGH, False), (WIDTHS, HIGH, True), (WIDTHS, dict.fromkeys(WIDTHS, NOTE), True), ({}, HIGH, False), ({}, dict.fromkeys(WIDTHS, NOTE), True)])
def test_a_level_note_at_the_height_is_not_the_widths(tmp_path, over, beside, rail):
    items = _set(tmp_path, [(ONE, "A-900", COLS, THREE)], PLAN_36, {"A-900": _elevations(tmp_path, over, beside, rail)})
    assert [q["tag"] for q in _asked(items)] == ["D-2"] and not _vif(items)


def test_the_note_at_the_width_still_counts_beside_level_heights(tmp_path):
    over = dict(WIDTHS, **{"D-2": NOTE})
    items = _set(tmp_path, [(ONE, "A-900", COLS, THREE)], PLAN_36, {"A-900": _elevations(tmp_path, over, dict.fromkeys(WIDTHS, "8'-0\""))})
    assert not _asked(items) and _vif(items) == ["D-2"]


@pytest.mark.parametrize("cell,said", [
    ("3'-2\" x 8'-0\" (HEIGHT V.I.F.)", False), ("3'-2\" x 8'-0\" - V.I.F. HEIGHT", False), ("3'-2\" x 8'-0\" (V.I.F. HGT)", False),
    ("3'-2\" x 8'-0\" (FRAME V.I.F.)", False), ("3'-2\" x 8'-0\" (WIDTH V.I.F.)", True), ("3'-2\" x 8'-0\" (WIDTH & HEIGHT V.I.F.)", True),
    ("2'-10\" V-I-F x 8'-0\"", True), ("V/I/F x 8'-0\"", True), ("2'-10\" (VERIFY @ FIELD) x 8'-0\"", True), ("CONFIRM IN FIELD x 8'-0\"", True),
    ("3'-0\" W x V.I.F. H", False), ("8'-0\" H x V.I.F. W", True)])
def test_a_note_in_the_size_cell_is_the_side_it_names(cell, said):
    assert sq.cell_says(cell) is said


@pytest.mark.parametrize("words", [
    "WIDTH & HEIGHT V.I.F.", "WIDTH AND HEIGHT VARIES", "V.I.F. OPENING WIDTH", "WIDTH SHALL BE VERIFIED IN FIELD", "WIDTH 2'-10\" V.I.F.",
    "VIF HEIGHT AND WIDTH", "WIDTH V-I-F", "WIDTH: V/I/F", "VERIFY WIDTH @ FIELD", "CONFIRM WIDTH IN FIELD", "WIDTH AS PER PLAN, V.I.F.",
    "DOOR WIDTH TO BE FIELD VERIFIED", "SELF CLOSING. WIDTH VARIES, SEE PLAN", "CONTRACTOR TO VERIFY OPENING WIDTH"])
def test_a_remark_at_the_width_however_it_is_worded(words):
    assert sq.words_say(words)


@pytest.mark.parametrize("words", [
    "FRAME WIDTH VARIES W/ WALL", "VERIFY THROAT WIDTH IN FIELD", "VERIFY JAMB WIDTH IN FIELD", "SADDLE WIDTH VARIES", "WALL WIDTH VARIES",
    "VERIFY WIDTH OF FRAME WITH WALL THICKNESS", "WIDTH VARIES WITH WALL THICKNESS", "HEIGHT V.I.F., WIDTH AS SHOWN",
    "WIDTH AS SHOWN. HEIGHT VARIES", "VERIFY WIDTH OF UNDERCUT", "HEIGHT V.I.F. WIDTH AS SHOWN"])
def test_a_remark_about_the_frame_or_the_height_is_not_the_doors_width(words):
    assert not sq.words_say(words)


@pytest.mark.parametrize("seed", range(20))
def test_a_word_that_is_not_ours_in_the_clause_is_never_a_note_at_the_width(seed):
    rnd = random.Random(seed)
    other = rnd.choice(["FRAME", "THROAT", "JAMB", "SADDLE", "WALL", "UNDERCUT", "LOUVER", "GLASS", "STOP", "CASING", "PANEL", "TRIM", "SILL", "ASTRAGAL", "STAIR"])
    for note in ("V.I.F.", "VARIES", "VERIFY IN FIELD", "TO BE FIELD VERIFIED", "V/I/F", "VERIFY @ FIELD"):
        words = [other, "WIDTH", note]
        rnd.shuffle(words)
        assert not sq.words_say(" ".join(words)), words
        assert not sq.cell_says(f"3'-2\" x 8'-0\" ({' '.join(words)})")
        assert sq.words_say(f"{other} BY OTHERS. " + " ".join(w for w in words if w != other))


@pytest.mark.parametrize("remark,asked", [("FRAME WIDTH VARIES W/ WALL", True), ("WIDTH & HEIGHT V.I.F.", False), ("WIDTH V.I.F.", False)])
def test_the_remark_decides_the_question(tmp_path, remark, asked):
    items = _set(tmp_path, [(ONE, "A-900", COLS, [_row("D-1", 36), _row("D-2", 38, remark)])], PLAN_36)
    assert bool(_asked(items)) is asked and bool(_vif(items)) is not asked


def test_a_column_about_the_frame_says_nothing_of_the_door(tmp_path):
    cols = ("DOOR #", "SIZE", "FRAME", "REMARKS")
    rows = [["D-1", "3'-0\" x 8'-0\"", "HM", ""], ["D-2", "3'-2\" x 8'-0\"", "WIDTH VARIES", ""]]
    assert [q["tag"] for q in _asked(_set(tmp_path, [(ONE, "A-900", cols, rows)], PLAN_36))] == ["D-2"]


# ── one mark in two schedules ──────────────────────────────────────────────

BLDG_A, BLDG_B = "BUILDING A DOOR SCHEDULE", "BUILDING B DOOR SCHEDULE"


def _two(tmp_path, a, b, a_doors, b_doors, titles=(FIRST, B_FIRST)):
    return _set(tmp_path, [(BLDG_A, "A-900", COLS, [_row("D-1", 36), a]), (BLDG_B, "B-900", COLS, [_row("D-1", 36), b])],
                {titles[0]: a_doors, titles[1]: b_doors})


def test_two_buildings_whose_doors_match_their_own_schedules_are_no_doubt(tmp_path):
    items = _two(tmp_path, _row("D-2", 36), _row("D-2", 38), [("D-2", 36, '36"')] * 3, [("D-2", 38, '38"')] * 3)
    assert not _asked(items) and not _doubts(items)
    (h,) = [i for i in items if i["kind"] == sq.BY_DOOR]
    assert "two door schedules" in h["detail"] and "A-900" in h["detail"] and "B-900" in h["detail"] and "V.I.F." not in h["detail"]


@pytest.mark.parametrize("a_width,plan", [(34, 34), (38, 38)])
def test_a_vif_note_in_the_other_buildings_schedule_is_no_question(tmp_path, a_width, plan):
    items = _two(tmp_path, _row("D-2", a_width), _row("D-2", 34, "WIDTH V.I.F."), [("D-2", plan, f'{plan}"')] * 3, [("D-2", 30, '30"')] * 3)
    assert not _asked(items) and not _doubts(items) and _vif(items) == ["D-2"]


def test_a_door_that_fits_neither_schedule_is_named_and_not_put_beside_a_row_that_may_be_anothers(tmp_path):
    items = _two(tmp_path, _row("D-2", 36), _row("D-2", 38), [("D-2", 30, '30"')], [("D-2", 38, '38"')])
    assert not _asked(items)
    (h,) = _doubts(items)
    assert "A-900" in h["detail"] and "B-900" in h["detail"] and '30"' in h["detail"] and "Size to settle" in h["detail"]


def test_a_plan_whose_title_names_the_building_is_held_against_that_buildings_row(tmp_path):
    titles = (("A-101", "BUILDING A - 1ST FLOOR PLAN"), ("B-101", "BLDG. B 1ST FLOOR PLAN"))
    items = _two(tmp_path, _row("D-2", 36), _row("D-2", 38), [("D-2", 36, '36"')], [("D-2", 36, '36"')] * 2, titles)
    (q,) = _asked(items)
    assert q["family"] == BLDG_B and q["count"] == 2 and q["places"][0]["sheet"] == "B-900" and q["places"][1]["sheet"] == "B-101"
    said = _doubts(_answer(items, q, "schedule"))
    assert [h["family"] for h in said if "Size chosen" in h["detail"]] == [BLDG_B]


def test_two_copies_of_one_row_are_one_question_and_the_answer_is_on_both(tmp_path):
    items = _two(tmp_path, _row("D-2", 38), _row("D-2", 38), [("D-2", 36, '36"')], [("D-2", 36, '36"')])
    (q,) = _asked(items)
    assert q["count"] == 2
    assert sorted(h["family"] for h in _doubts(_answer(items, q, "schedule")) if "Size chosen" in h["detail"]) == [BLDG_A, BLDG_B]


def test_a_revised_schedule_that_adds_the_note_is_read(tmp_path):
    items = _set(tmp_path, [(ONE, "A-900", COLS, [_row("D-1", 36), _row("D-3", 34)]), (ONE, "A-901", COLS, [_row("D-1", 36), _row("D-3", 34, "WIDTH V.I.F.")])],
                 {FIRST: [("D-3", 30, '30"')] * 3})
    assert not _asked(items) and not _doubts(items) and _vif(items) == ["D-3"]


# ── size labels: windows, and doors ────────────────────────────────────────

def _labels(tag, kind, plans, schedule=(38, 96)):
    def pairs(size, n):
        return [{"tag": tag, "w": size[0], "h": size[1], "text": f'{size[0]}" x {size[1]}"', "box": [10 * i, 10, 10 * i + 8, 18], "tag_box": [0, 0, 1, 1]} for i in range(n)]
    reads = [{"page": {"label": "A-900"}, "pairs": pairs(schedule, 1)}]
    reads += [{"page": {"label": s}, "pairs": [p for size, n in got for p in pairs(size, n)]} for s, got in plans.items()]
    return [dict(i, record_type="set_health", project_id="p", content={"A-900": "a", "A-101": "b", "A-102": "c"})
            for i in pdg.size_findings(reads, {tag: kind}, ["A-900"], "filed")]


def test_a_window_the_app_itself_flags_is_asked_once_with_every_size_and_its_true_count():
    items = _labels("W2", "window", {"A-101": [((36, 96), 20), ((38, 96), 2)], "A-102": [((32, 96), 12)]})
    assert len(items) == 2
    (q,) = _asked(items)
    assert q["question"] == 'Window type W2. The window schedule says 38" wide. The floor plan says 36" and 32". Which size will you order?'
    assert q["count"] == 32 and q["also_line"] == "Also at 31 more places" and [c["text"] for c in q["choices"]][:3] == ['38"', '36"', '32"']
    unit = {"kind": "schedule_unit_size", "record_type": "set_health", "subject": "W2", "family": "WINDOW SCHEDULE", "detail": "d"}
    (before,) = _doubts(sq.apply("p", [unit] + items, {}))
    assert 'Size to settle: 38" or 36" or 32"' in before["detail"]
    (after,) = _doubts(_answer([unit] + items, q, "schedule"))
    assert 'Size chosen: 38" wide' in after["detail"]


def test_a_label_is_never_a_second_question_about_a_door(tmp_path):
    labels = _labels("D-2", "door", {"A-101": [((36, 96), 2)]})
    items = _set(tmp_path, [(ONE, "A-900", COLS, THREE)], PLAN_36, labels=labels)
    assert len(_asked(items)) == 1 and len(_doubts(sq.apply("p", items, {}))) == 1


def test_a_label_of_a_vif_type_is_its_width_and_no_disagreement(tmp_path):
    labels = _labels("D-2", "door", {"A-101": [((36, 96), 2)], "A-102": [((30, 96), 4)]}) + [
        {"kind": pdg.KIND_CHECKED, "found": 2, "detail": "Drawings checked against themselves: 7 labels. 2 disagreements found."}]
    items = _set(tmp_path, [(ONE, "A-900", COLS, [_row("D-1", 36), _row("D-2", 38, "WIDTH V.I.F.")])], PLAN_36, labels=labels)
    assert not _asked(items) and not [i for i in items if i["kind"] == pdg.KIND_SIZE]
    (h,) = [i for i in items if i["kind"] == sq.BY_DOOR]
    assert [(w["width_in"], w["count"]) for w in h["by_width"]] == [(30.0, 4), (36.0, 2)] and "30\" at 4 doors" in h["detail"]
    (c,) = [i for i in items if i["kind"] == pdg.KIND_CHECKED]
    assert c["found"] == 0 and c["detail"].endswith("0 disagreements found.")


def test_a_window_with_the_note_at_its_width_is_never_asked(tmp_path):
    windows = ("WINDOW SCHEDULE", "A-900", ("WINDOW #", "SIZE", "TYPE", "REMARKS"), [["W1", "3'-0\" x 5'-0\"", "DH", ""], ["W2", "3'-2\" x 8'-0\"", "DH", "WIDTH V.I.F."]])
    items = _set(tmp_path, [windows], {FIRST: [("D-1", 36, '36"')]}, labels=_labels("W2", "window", {"A-101": [((36, 96), 5)]}))
    assert not _asked(items) and not _doubts(sq.apply("p", items, {}))
    (h,) = [i for i in items if i["kind"] == sq.BY_DOOR]
    assert '36" at 5 windows' in h["detail"] and "windows 5" in sq.split_words(h, None) and "door type" not in h["detail"].lower()


# ── a schedule drawn as elevations ─────────────────────────────────────────

def test_a_schedule_drawn_as_elevations_is_held_against_the_plan(tmp_path):
    doc = fitz.open()
    page = doc.new_page(width=1400, height=900)
    for i, (mark, size) in enumerate((("F1", '38" x 96"'), ("F2", '36" x 96"'), ("F3", '30" x 96"'))):
        page.draw_rect(fitz.Rect(130 + 200 * i, 100, 190 + 200 * i, 260))
        page.insert_text((152 + 200 * i, 290), mark, fontsize=9)
        page.insert_text((138 + 200 * i, 304), size, fontsize=9)
    s = {"name": ONE, "columns": [], "rows": [], "tier": "text_layer", "sheet_number": "A-900", "form": "panels_text", "marks": ["F1", "F2", "F3"], "qty": {},
         "shapes": {m: "rect" for m in ("F1", "F2", "F3")}, "sizes": {"F1": [38.0, 96.0], "F2": [36.0, 96.0], "F3": [30.0, 96.0]}, "read_from": ["A-900"]}
    items = _set(tmp_path, [s], {FIRST: [("F1", 36, '36"')] * 3 + [("F2", 36, '36"')]}, {"A-900": base._open(doc, tmp_path)})
    (q,) = _asked(items)
    assert q["tag"] == "F1" and q["count"] == 3 and q["places"][0]["box"] and [c["text"] for c in q["choices"]][:2] == ['38"', '36"']


# ── a table with a row for every door ──────────────────────────────────────

BY_DOOR_COLS = ("DOOR NO.", "SIZE", "DOOR TYPE", "REMARKS")


def test_numbers_that_may_be_the_rooms_ask_no_size(tmp_path):
    """bare numbers name doors when the doors they stand at are drawn as the schedule says; here nearly none is, so the
    numbers may be the rooms' and no size is asked of them: each is named instead"""
    rows = [[f"{n}", "3'-2\" x 8'-0\"", "A", ""] for n in range(101, 107)] + [["107", "3'-0\" x 8'-0\"", "B", ""]]
    items = _set(tmp_path, [(ONE, "A-900", BY_DOOR_COLS, rows)], {FIRST: [(r[0], 36, '36"') for r in rows]})
    assert not _asked(items)
    assert {h["subject"] for h in items if "the door's mark or a room's number is not shown" in h["detail"]} == {r[0] for r in rows}


@pytest.mark.parametrize("prefix,asked,more", [("", 4, 12), ("D-", 6, 1)])
def test_a_row_for_every_door_is_one_question_for_the_type(tmp_path, prefix, asked, more):
    """(bare numbers are the doors' where the other doors are drawn as their rows say)"""
    rows = [[f"{prefix}{n}", "3'-2\" x 8'-0\"", "A", ""] for n in range(101, 101 + asked)] \
        + [[f"{prefix}{101 + asked + i}", "3'-0\" x 8'-0\"", "B", ""] for i in range(more)]
    items = _set(tmp_path, [(ONE, "A-900", BY_DOOR_COLS, rows)], {FIRST: [(r[0], 36, '36"') for r in rows]})
    (q,) = _asked(items)
    assert q["count"] == asked and q["question"].startswith(f"Door type A (doors {prefix}101, {prefix}102, {prefix}103 and {asked - 3} more). The door schedule says 3'-2\" wide.")
    said = [h for h in _doubts(_answer(items, q, "schedule")) if "Size chosen: 3'-2\"" in h["detail"]]
    assert sorted(h["subject"] for h in said) == [r[0] for r in rows[:asked]]
    # a bare number at a door drawn another width than its row says is not in the count, and its size line says so
    assert all(("Not in the count" if not prefix else "Counted once") in h["detail"] for h in _doubts(items))


def test_a_type_table_with_a_column_of_leaf_designs_keeps_its_own_types(tmp_path):
    rows = [["D-1", "3'-2\" x 8'-0\"", "A", ""], ["D-2", "3'-2\" x 8'-0\"", "A", ""]]
    items = _set(tmp_path, [(ONE, "A-900", COLS, rows)], {FIRST: [("D-1", 36, '36"')] * 2 + [("D-2", 36, '36"')] * 3})
    assert [(q["tag"], q["count"]) for q in _asked(items)] == [("D-2", 3), ("D-1", 2)]


# ── the figures as the sheet prints them ───────────────────────────────────

def test_a_metric_schedule_is_quoted_as_printed(tmp_path):
    cols = ("DOOR #", "SIZE (mm)", "TYPE", "REMARKS")
    items = _set(tmp_path, [(ONE, "A-900", cols, [["D-1", "900 x 2100", "HM", ""], ["D-2", "965 x 2100", "HM", ""]])],
                 {FIRST: [("D-1", 36, '36"'), ("D-2", 36, '36"')]})
    (q,) = _asked(items)
    assert "The door schedule says 965 mm (about 3'-2\") wide." in q["question"] and q["choices"][0]["text"] == "965 mm (about 3'-2\")"
    text = " ".join([q["question"], q["where"], q["help"], q["alt"]] + [h["detail"] for h in items] + [h["detail"] for h in _answer(items, q, "schedule")])
    assert "." not in "".join(c for c in __import__("re").sub(r"(?<!\d)\.|\.(?!\d)", "", text))


def test_an_inch_or_less_apart_is_named_and_leaves_nothing_to_settle(tmp_path):
    rows = [_row("D-1", 36), ["D-2", "3'-0 1/2\" x 8'-0\"", "HM", ""]]
    items = _set(tmp_path, [(ONE, "A-900", COLS, rows)], {FIRST: [("D-2", 36, '36"')]})
    (h,) = _doubts(items)
    assert not _asked(items) and "3'-0 1/2\"" in h["detail"] and "to settle" not in h["detail"] and "less than an inch" in h["detail"]


def test_a_width_the_plan_prints_in_feet_is_quoted_in_feet(tmp_path):
    items = _set(tmp_path, [(ONE, "A-900", COLS, THREE)], {FIRST: [("D-2", 36, "3'-0\"")] * 2})
    (q,) = _asked(items)
    assert "The floor plan says 3'-0\"." in q["question"] and [c["text"] for c in q["choices"]][:2] == ["3'-2\"", "3'-0\""]


@pytest.mark.parametrize("v,said", [(38, "3'-2\""), (36.5, "3'-0 1/2\""), (35.75, "2'-11 3/4\""), (35.9999, "3'-0\""), (30, "2'-6\"")])
def test_feet_never_prints_a_decimal(v, said):
    assert sq.feet(v) == said


# ── which doors an answer is about ─────────────────────────────────────────

def _place(width, leaves=1):
    return {"mark": "D-2", "sheet": "A-101", "box": [1, 1, 9, 9], "label": [2, 2, 3, 3], "tag": None, "near": "", "levels": ["1"], "crowd": 0, "width_in": float(width), "leaves": leaves}


@pytest.mark.parametrize("marks,stated,doubt", [(2, 36, False), (2, 72, False), (1, 36, True), (1, 72, False), (2, 40, True)])
def test_a_mark_over_each_of_two_leaves_agrees_with_a_row_that_gives_the_leaf_or_the_pair(monkeypatch, marks, stated, doubt):
    from types import SimpleNamespace
    from lib import plan_tag_symbols as pts
    tag = {"text": "F1", "x": 50.0, "y": 50.0}
    door = {"tags": [tag, dict(tag, x=90.0)][:marks], "n": 2, "width_in": 36.0, "drawn_in": 36.0, "box": (40, 40, 100, 60), "centre": (70, 50)}
    words = [("F1", 45, 45, 55, 55, 0), ('36"', 60, 45, 70, 55, 0)]
    monkeypatch.setattr(pts, "word_frame", lambda page: (words, ""))
    page = SimpleNamespace(size_doors=[door])
    row = {"mark": "F1", "kind": "door", "family": ONE, "sheet": "A-900", "width_in": float(stated), "height_in": 84.0, "size_text": "",
           "width_said": "", "height_said": "", "in_inches": True}
    facts = sq.page_facts(page, "A-101", ["1"], [row], ["F1"], lambda p: ([], None))
    assert len(facts) == 1 and facts[0]["leaves"] == 2
    read = {(ONE, "F1"): {"vif": False, "remark": None, "place": None, "row": row, "all": [row], "could": [float(stated)]}}
    assert bool([i for i in sq.settle([], facts, read, [row], "filed") if i["kind"] == sq.DOUBT]) is doubt


def _doubt(doors, agree=0):
    row = {"mark": "D-2", "width_in": 38.0, "words": "", "family": ONE, "sheet": "A-900", "kind": "door", "size_text": ""}
    fact = {"row": row, "place": {"sheet": "A-900", "box": [1, 1, 2, 2], "mark_box": None}, "remark": None}
    return dict(sq._doubt(ONE, "D-2", fact, 38.0, doors, "filed", agree), content={"A-900": "a", "A-101": "b"})


@pytest.mark.parametrize("choice", ["schedule", "plan", "frame"])
def test_an_answer_names_the_pairs_it_is_not_about_and_leaves_them_to_settle(choice):
    h = _doubt([_place(36)] * 5 + [_place(36, 2)] * 3)
    (q,) = _asked([h])
    assert q["count"] == 5 and "3 doors" in q["where"]
    (after,) = _doubts(_answer([h], q, choice))
    assert "at the 5 doors" in after["detail"] and "3 doors" in after["detail"] and "two 36\" leaves" in after["detail"] and "Size to settle" in after["detail"]


@pytest.mark.parametrize("choice", ["plan", "frame"])
def test_an_answer_leaves_the_doors_that_print_the_schedules_size(choice):
    h = _doubt([_place(36)] * 2, agree=7)
    (q,) = _asked([h])
    (after,) = _doubts(_answer([h], q, choice))
    assert ("order the door 3'-0\" wide for every door of the type" in after["detail"] and "stay" not in after["detail"] if choice == "frame" else
            "at the 2 doors" in after["detail"] and "The 7 doors printed 3'-2\" stay so" in after["detail"])


def test_with_two_sizes_on_the_plan_no_button_says_the_bigger_one_and_every_size_has_one():
    h = _doubt([_place(w) for w in (36, 36, 34, 32, 30)])
    (q,) = _asked([h])
    assert [c["text"] for c in q["choices"]] == ["3'-2\"", '36"', '30"', '32"', '34"', "Each door as the plan prints it", "Ask the architect", "Not sure"]
    assert "with its frame" not in q["help"] and sq.answer_doc(q, "frame") is None


# ── asking the architect, and changing an answer ───────────────────────────

def test_a_question_put_to_the_architect_waits_for_the_reply():
    h = _doubt([_place(36)] * 2)
    (q,) = _asked([h])
    assert not q["waiting"] and "Door type D-2" in q["architect_line"] and "A-900" in q["architect_line"] and "A-101" in q["architect_line"]
    (again,) = sq.every("p", [h], base._answered(q, "architect"))
    assert again["waiting"] and again["picked"] == "architect" and again["answer"] not in ("yes", "no")
    (other,) = sq.every("p", [h], base._answered(q, "plan"))
    assert other["answer"] == "yes" and other["chosen"] == 'Door type D-2: 36", 2 doors' and "Ann A" in other["chosen_by"]
