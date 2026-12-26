"""The sheets round a floor's plan: how a column schedule names its stories and writes its sizes, a sheet that only speaks of a schedule, a note
that sends the reader to another sheet, the architect's plan, and how long the reading of them takes. Invented sheets only."""

from __future__ import annotations

import random

import pytest

fitz = pytest.importorskip("fitz")

from tests import test_columns_by_mark_any as A  # noqa: E402
from tests import test_columns_places as X  # noqa: E402
from tests import test_columns_shown as S  # noqa: E402
from lib import plan_column_certificate as CERT  # noqa: E402
from lib import plan_columns_by_mark as CM  # noqa: E402
from lib import plan_eta as ETA  # noqa: E402
from lib.plan_page import open_page  # noqa: E402


# ── the names of the stories ──────────────────────────────────────────────

@pytest.mark.parametrize("text, level", [
    ("T.O. 2ND FLOOR", "FLOOR_2"), ("TOP OF 2ND FLOOR", "FLOOR_2"), ("T.O.S. 3RD FLOOR", "FLOOR_3"), ("T/SLAB 2ND FLOOR", "FLOOR_2"), ("T.O. ROOF", "ROOF"),
    ("2ND STORY", "FLOOR_2"), ("1ST FLOOR TO 2ND FLOOR", "FLOOR_1"), ("2ND FLOOR (+10'-4\")", "FLOOR_2"),
    ("2ND FLOOR ELEV. +10.33'", "FLOOR_2"), ("2ND FLOOR", "FLOOR_2"),
    ("1ST FLOOR TO 3RD FLOOR", None), ("2ND FLOOR TO ROOF", None), ("4TH FLOOR TO ROOF", None), ("TOP OF FOOTING", None), ("TOP OF SLAB", None), ("ELEV.: 10'-4\"", None), ("UP TO 2ND FLOOR", None), ("TO", None)])
def test_the_name_of_a_story_is_read_as_offices_write_it(text, level):
    assert CM.floor_label(text) == level


@pytest.mark.parametrize("text, row", [
    ("2ND FLOOR TO ROOF", "FLOOR_2>ROOF"), ("4TH FLOOR TO ROOF", "FLOOR_4>ROOF"), ("1ST FLOOR TO 3RD FLOOR", "FLOOR_1>FLOOR_3"), ("2ND FLOOR THRU 5TH FLOOR", "FLOOR_2>FLOOR_5"),
    ("2ND - 4TH FLOOR", "FLOOR_2>FLOOR_4"), ("CELLAR TO 2ND FLOOR", "CELLAR>FLOOR_2"), ("1ST FLOOR TO 2ND FLOOR", "FLOOR_1"), ("2ND FLOOR", "FLOOR_2"), ("T.O. 2ND FLOOR", "FLOOR_2"),
    ("2ND FLOOR EL. +12'-0\"", "FLOOR_2"), ("ROOF TO MECH. FLOOR", None), ("SIZE", None)])
def test_a_row_that_runs_over_several_stories_is_never_read_as_one(text, row):
    assert CM.row_label(text) == row


def rows(path, names, sizes, two_lines=False, blank=None):
    """A schedule ruled in rows with these names, from the top, and `sizes[k][i]` in row k under mark i; None: a blank, or the word `blank`."""
    doc = fitz.open()
    sh = A.Sh(doc)
    x0, y0, cw, rh, n = 460, 200, 80, 90, len(sizes[0])
    sh.text(800, 90, "COLUMN SCHEDULE", 16)
    for k in range(len(names) + 1):
        sh.line((x0 - 180, y0 + rh * k), (x0 + cw * n, y0 + rh * k), 0.6)
    for x in [x0 - 180] + [x0 + cw * i for i in range(n + 1)]:
        sh.line((x, y0 - 40), (x, y0 + rh * len(names)), 0.6)
    for i in range(n):
        sh.text(x0 + cw * (i + 0.5), y0 - 20, f"C{i + 1}", 9)
    for k, name in enumerate(names):
        y = y0 + rh * (k + 0.5)
        for d, t in zip((-6, 6), name.split(" TO ")) if two_lines and " TO " in name else ((0, name),):
            sh.text(x0 - 90, y + d, t if d <= 0 else f"TO {t}", 8)
        for i in range(n):
            if sizes[k][i]:
                sh.text(x0 + cw * (i + 0.5), y - 7, sizes[k][i], 8)
                sh.text(x0 + cw * (i + 0.5), y + 8, "8-#8", 8)
            elif blank:
                sh.text(x0 + cw * (i + 0.5), y, blank, 8)
    doc.save(str(path))


KNOWN = ["FLOOR_1", "FLOOR_2", "FLOOR_3", "FLOOR_4", "FLOOR_5", "ROOF"]


@pytest.mark.parametrize("two_lines", [False, True])
def test_a_row_over_several_stories_gives_its_size_to_each_of_them(tmp_path, two_lines):
    rows(tmp_path / "s.pdf", ["2ND FLOOR TO ROOF", "1ST FLOOR"], [["24X12"] * 6, ["30X20"] * 6], two_lines)
    got, _cells_ = _cells(tmp_path / "s.pdf")
    whole = CM.merge_schedules([("S-301", got)], KNOWN)
    assert not whole["gaps"] and not got["gaps"]
    for i in range(1, 7):
        assert whole["cells"][f"C{i}"] == {"FLOOR_1": SIZES["30X20"], **{f"FLOOR_{k}": SIZES["24X12"] for k in range(2, 6)}}
        assert CM.stories_at(whole, "FLOOR_4") and not any(CM.ends_at(whole, f"C{i}", lv) for lv in KNOWN[1:5])


def test_a_row_whose_stories_are_not_read_is_told_and_ends_nothing(tmp_path):
    rows(tmp_path / "s.pdf", ["MECH. FLOOR TO ROOF", "2ND FLOOR", "1ST FLOOR"], [["24X12"] * 6, ["24X12"] * 6, ["30X20"] * 6])
    got, _cells_ = _cells(tmp_path / "s.pdf")
    whole = CM.merge_schedules([("S-301", got)], KNOWN)
    assert {g["mark"] for g in whole["gaps"] if g["level"] is None} == {f"C{i}" for i in range(1, 7)}
    assert all("MECH. FLOOR TO ROOF" in g["why"] for g in whole["gaps"])
    assert not any(CM.ends_at(whole, f"C{i}", "FLOOR_3") for i in range(1, 7))


def test_rows_that_overlap_are_asked(tmp_path):
    rows(tmp_path / "s.pdf", ["4TH FLOOR", "2ND FLOOR TO 5TH FLOOR", "1ST FLOOR"], [["24X12"] * 6, ["24X16"] * 6, ["30X20"] * 6])
    got, _cells_ = _cells(tmp_path / "s.pdf")
    whole = CM.merge_schedules([("S-301", got)], KNOWN)
    assert whole["cells"]["C1"]["FLOOR_2"] is None and any(g["level"] == "FLOOR_2" and "does not fit" in g["why"] for g in whole["gaps"])


@pytest.mark.parametrize("word, asked", [(None, True), ("-", False)])
def test_a_table_left_blank_over_each_size_is_asked_unless_it_says_none(tmp_path, word, asked):
    """one size at the foot of each column and nothing in the stories over it: the size may be for all of them"""
    rows(tmp_path / "s.pdf", ["5TH FLOOR", "4TH FLOOR", "3RD FLOOR", "2ND FLOOR", "1ST FLOOR"], [[None] * 6] * 4 + [["24X12"] * 6], blank=word)
    got, _cells_ = _cells(tmp_path / "s.pdf")
    assert bool(got["gaps"]) == asked and CM.ends_at(got, "C1", "FLOOR_2") == (not asked)


def test_one_size_on_a_line_with_no_heads_at_every_column_is_asked(tmp_path):
    """the same line at each column is no rule of the table where it has the one size of the column on it"""
    table(tmp_path / "s.pdf", lambda i: [(5, 0)], "{}", False, heads=False)
    got, cells = _cells(tmp_path / "s.pdf")
    assert got["gaps"] and all(cells.get((f"C{i}", f"FLOOR_{k}")) is None and (f"C{i}", f"FLOOR_{k}") in cells for i in range(1, 9) for k in range(2, 6))
    assert not any(CM.ends_at(got, f"C{i}", lv) for i in range(1, 9) for lv in ("FLOOR_2", "FLOOR_3", "FLOOR_4", "FLOOR_5"))


LEVELS = ["ROOF", "5TH FLOOR", "4TH FLOOR", "3RD FLOOR", "2ND FLOOR", "1ST FLOOR"]
SIZES = {"24X12": ("rect", 12.0, 24.0), "24X16": ("rect", 16.0, 24.0), "30X20": ("rect", 20.0, 30.0)}


def table(path, spans, name="T.O. {}", height=True, letter="C", n=8, heads=True, rule=False, parted=False):
    """A schedule with the stories on level lines: an arrow from level to level carries each size, `spans(i)` the stories each arrow of column i
    runs through, written as (from, to) line. Returns the true sizes."""
    doc = fitz.open()
    sh = A.Sh(doc)
    x0, y0, cw, rh = 420, 160, 60, 140
    sh.text(900, 100, "COLUMN SCHEDULE", 16)
    ys = [y0 + 110 + rh * k for k in range(6)]
    bot = ys[-1] + 60
    for y, w in ((y0, 1.2), (y0 + 40, 1.2), (bot, 1.2)):
        sh.line((x0 - 230, y), (x0 + cw * n, y), w)
    for y, t in zip(ys, LEVELS):
        sh.line((x0 - 230, y), (x0 + cw * n, y), 0.5)
        sh.text(x0 - 170, y - 7, name.format(t), 9)
        if height:
            sh.text(x0 - 170, y + 8, "ELEV.: 10'-4\"", 9)
    for i in range(n + 1):
        sh.line((x0 + cw * i, y0), (x0 + cw * i, bot), 0.7)
    r, truth = random.Random(3), {}
    for i in range(n):
        u = x0 + cw * (i + 0.5)
        sh.text(u, y0 + 20, f"{letter}{i + 1}", 9)
        for a, b in spans(i):
            z = r.choice(sorted(SIZES))
            mid = (ys[a - 1] + ys[a]) / 2
            if not rule:
                for p, q in ((ys[b], mid - 8), (mid + 8, ys[a])) if parted else ((ys[b], ys[a]),):
                    sh.line((u, p), (u, q), 0.7)
            for y, g in ((ys[b], 1), (ys[a], -1)) if heads and not rule else ():
                sh.path([[(u, y), (u - 2, y + g * 9), (u + 2, y + g * 9)]], stroke=None, fill=A.BLK)
            sh.text(u if parted else u - 14, (ys[a - 1] + ys[a]) / 2, z, 6)
            sh.text(u + 14, mid + (14 if parted else 0), "8#7", 6)
            for k in (a - 1,) if rule else range(b, a):
                truth[(f"{letter}{i + 1}", CM.floor_label(LEVELS[k + 1]))] = SIZES[z]
        if rule:                                                       # the line between the sizes and the bars
            sh.line((u, y0 + 40), (u, bot), 0.4)
    doc.save(str(path))
    return truth


def _cells(path):
    page = open_page(str(path), 1)
    try:
        got = CM.read_schedule(page)
    finally:
        page.close()
    return got, {(m, lv): z for m, row in got["cells"].items() for lv, z in row.items()} if got else {}


@pytest.mark.parametrize("name, height", [("T.O. {}", True), ("{}", False)])
@pytest.mark.parametrize("spans", [lambda i: [(5, 0)], lambda i: [(5, 3), (3, 0)] if i % 2 else [(5, 0)], lambda i: [(k + 1, k) for k in range(5)]],
                         ids=["one size all the way", "two sizes", "a size a story"])
def test_a_size_written_once_on_an_arrow_is_the_size_of_every_story_it_runs_through(tmp_path, spans, name, height):
    truth = table(tmp_path / "s.pdf", spans, name, height)
    got, cells = _cells(tmp_path / "s.pdf")
    assert got and cells == truth and not got["gaps"]


def test_an_arrow_parted_by_its_size_is_one(tmp_path):
    truth = table(tmp_path / "s.pdf", lambda i: [(5, 0)], "{}", False, parted=True)
    got, cells = _cells(tmp_path / "s.pdf")
    assert cells == truth and not got["gaps"]


def test_a_line_with_no_head_is_asked_and_a_rule_of_the_table_says_nothing(tmp_path):
    truth = table(tmp_path / "s.pdf", lambda i: [(5, 0)] if i == 2 else [(k + 1, k) for k in range(5)], "{}", False, heads=False)
    got, cells = _cells(tmp_path / "s.pdf")
    assert {k for k, z in cells.items() if z is None} == {("C3", f"FLOOR_{k}") for k in range(2, 6)} and len(got["gaps"]) == 4
    assert all(cells[k] in (z, None) for k, z in truth.items())
    truth = table(tmp_path / "t.pdf", lambda i: [(k + 1, k) for k in range(5)], "{}", False, rule=True)
    got, cells = _cells(tmp_path / "t.pdf")
    assert cells == truth and not got["gaps"]


def test_a_story_that_no_arrow_reaches_has_no_column(tmp_path):
    truth = table(tmp_path / "s.pdf", lambda i: [(5, 2)] if i % 3 == 1 else [(5, 0)], "{}", False)
    got, cells = _cells(tmp_path / "s.pdf")
    assert cells == truth and ("C2", "FLOOR_4") not in cells and ("C2", "FLOOR_3") in cells and not got["gaps"]


def test_an_elevators_name_makes_no_schedule_of_a_plan(tmp_path):
    """marks in a row with sizes under them, on a plan with the word ELEV. at the side"""
    doc = fitz.open()
    sh = A.Sh(doc)
    sh.text(900, 1500, "COLUMN CENTERLINE", 9)
    for k in range(5):
        sh.text(400 + 150 * k, 500, f"C{k + 1}", 9)
        sh.text(400 + 150 * k, 560, "12X24", 9)
    sh.text(200, 560, "ELEV.", 9)
    doc.save(str(tmp_path / "s.pdf"))
    assert _cells(tmp_path / "s.pdf")[0] is None


# ── the other sheets of the set ───────────────────────────────────────────

CASES = {}


def case(f):
    CASES[f.__name__] = f
    return f


NOTES = ["1. ALL COLUMNS SHALL BE CAST IN PLACE CONCRETE OF 5000 PSI.", "2. SPLICE ALL VERTICAL BARS ABOVE THE SLAB.", "3. TIES SHALL BE SPACED AS NOTED.",
         "4. DOWELS SHALL MATCH THE BARS ABOVE.", "5. SUBMIT SHOP DRAWINGS FOR REVIEW.", "6. PROVIDE CHAIRS AND SPACERS.", "7. CLEAN ALL JOINTS.",
         "8. CURE FOR SEVEN DAYS.", "9. TEST CYLINDERS SHALL BE TAKEN DAILY.", "10. NO WATER SHALL BE ADDED ON SITE."]


def notes_sheet(s, more=()):
    sh = A.Sh(s.doc)
    s.add("S-401", "COLUMN SCHEDULE & NOTES")
    sh.text(600, 200, "COLUMN NOTES", 16)
    for k, t in enumerate(NOTES + list(more)):
        sh.text(700, 260 + 22 * k, t, 9)
    return sh


@case
def a_page_of_notes_titled_as_a_schedule(s):
    X.base(s)
    notes_sheet(s)
    return {"count": 20, "exact": True}


@case
def a_page_that_may_hold_a_schedule_that_was_not_read(s):
    X.base(s)
    notes_sheet(s, ["COLUMN AT LOBBY 24 X 36 WITH 12 #9"])
    return {"count": 20, "exact": False, "says": "could not be read"}


@case
def a_note_that_names_a_sheet_of_general_notes(s):
    sh, got = X.base(s)
    sh.text(1500, 1200, "SEE S-001 FOR GENERAL NOTES AND TYPICAL DETAILS", 8)
    return {"count": 20, "exact": True}


@case
def a_note_that_names_a_sheet_the_plan_goes_on_in(s):
    sh, got = X.base(s)
    sh.text(1500, 1200, "SEE S-001 FOR GENERAL NOTES", 8)
    sh.text(1500, 1230, "SEE S-001 FOR CONTINUATION", 8)
    return {"count": 20, "exact": False, "says": "is not in the set"}


@pytest.mark.parametrize("name", list(CASES))
def test_what_another_sheet_can_hold(tmp_path, name):
    s = A.Set(A.name_number(name) * 100)
    S.holds(s, dict(CASES[name](s), judge=False), tmp_path)


def test_a_length_of_wall_is_told_only_where_the_scale_is_known():
    """a sheet of details has no one scale: nothing on it is called too long for a column, and it is read to its end"""
    piece, ends = {"box": (106.0, 294.0, 190.0, 300.0)}, [(100.0, 100.0, 106.0, 300.0), (190.0, 100.0, 196.0, 300.0)]
    assert CM._wall_to_wall(piece, [], ends, 1.125) and not CM._wall_to_wall(piece, [], ends, None)
    assert not CM._wall_to_wall(piece, [], ends[:1], 1.125)


@pytest.mark.parametrize("filled", [False, True])
def test_an_architects_plan_is_read_whole_only_where_it_has_columns_to_compare(tmp_path, filled, monkeypatch):
    s = A.Set(7)
    X.base(s)
    sh = A.Sh(s.doc)
    s.add("A-102", "2ND FLOOR PLAN")
    s.pages[-1]["discipline"] = "A"
    X.flush(s, sh, style=None if filled else "plain")
    path = str(tmp_path / "s.pdf")
    s.doc.save(path)
    read, whole = [], CM.read_plan
    monkeypatch.setattr(CM, "read_plan", lambda pg, *a, **k: (read.append(k["title"]), whole(pg, *a, **k))[1])
    told = []
    res = CM.read_set(s.pages, lambda p: open_page(path, p["page_number"]), lambda done, total: told.append((done, total)))
    f = res["floors"]["FLOOR_2"]
    assert f["count"] == 20 and CERT.floor_exact(f)
    if filled:
        assert f["architect"]["compared"] and f["architect"]["agrees"] and "2ND FLOOR PLAN" in read
    else:
        assert "2ND FLOOR PLAN" not in read
        assert f["architect"] == {"compared": False, "why": "A-102 was not compared: it shows no filled column of its size carrying a mark of the schedule"}
    # and each sheet read is told, the number that is left never growing but by a sheet that had to be read more
    assert [d for d, _t in told] == list(range(1, len(read) + 1)) and all(d <= t for d, t in told) and told[-1][0] == told[-1][1]


# ── how long it takes ─────────────────────────────────────────────────────

def _left(at, sub=None, own=(), others=()):
    return ETA.reading_only({"running": True, "elapsed_s": 900.0 + at, "stage": "structure", "stage_kind": "stage", "stage_elapsed_s": at, "planned": {}, "done": {},
                         "stage_seconds": {}, "occurrences": {s: 1 for s in ETA.ALL_STAGES if s not in ("structure", "model3d", "writing")}, "tracks_total": 1,
                         "units": {"a": 20, "m": 0, "p": 0, "s": 26, "all": 60, "tracks": 1}, "sub": sub}, own, others)


def test_the_first_reading_of_a_set_allows_for_its_columns():
    # 26 structural sheets: minutes, not half a minute (4 to 8 s a sheet since the step was made faster, 15 to 26 before: 2026-12-26)
    assert _left(5)["high_s"] >= 240
    assert not _left(60)["slow"] and not _left(150)["slow"]


def test_a_reading_made_before_columns_were_counted_says_nothing_of_how_long_they_take():
    old = {"stage_seconds": {"structure": 0.4}, "stage_units": {"structure": 26}}
    assert _left(5, own=[old]) == _left(5) == _left(5, others=[old])
    new = {"stage_seconds": {"structure": 300.0}, "stage_units": {"structure": 26}, "stage_revs": ETA.revs(["structure"])}
    assert _left(5, own=[old, new])["low_s"] == _left(5, own=[new])["low_s"] != _left(5)["low_s"]


def test_the_time_left_follows_the_sheets_once_they_are_told():
    half = _left(200, {"stage": "structure", "done": 13, "total": 26, "elapsed_s": 200.0})
    most = _left(380, {"stage": "structure", "done": 25, "total": 26, "elapsed_s": 380.0})
    assert most["high_s"] < half["high_s"] and most["low_s"] < half["low_s"]


def test_the_pairs_of_plans_are_told_after_the_sheets_read_for_columns(monkeypatch):
    """laying the plans of a floor on one another goes on for minutes after the last column is counted, or where none is"""
    from lib import plan_structural as ST
    pages = [{"sheet_number": f"S-10{k}", "page_id": str(k)} for k in range(3)]
    monkeypatch.setattr(ST, "pair_by_level", lambda *a, **k: {"offset": 0, "refused": [], "pairs": [
        {"s": pages[k], "a": pages[k], "level": f"FLOOR_{k + 1}"} for k in range(2)]})
    monkeypatch.setattr(ST, "_corroborate_below", lambda staged, *a: staged.clear())
    monkeypatch.setattr(ST.PS, "load_sheet", lambda pg: {"att": []})
    monkeypatch.setattr(ST, "register_pair", lambda a, b, **k: {})
    monkeypatch.setattr(ST, "read_structure", lambda pg, *a: {})

    class Pg:
        drawings = [{"layer": "x"}]

        def close(self):
            pass
    for reads, want in ((3, [(0, 5), (1, 5), (2, 5), (3, 5), (4, 5), (5, 5)]), (0, [(0, 5), (1, 2), (2, 2)])):
        def read_set(pages, open_page, tick=None, reads=reads):
            for k in range(reads):
                tick(k + 1, reads)
        monkeypatch.setattr(CM, "read_set", read_set)
        told = []
        ST.run_track(pages, lambda p: Pg(), track="filed", tick=lambda d, t: told.append((d, t)))
        assert told == want


def test_two_tracks_are_told_as_one_run(monkeypatch):
    from lib import plan_structural as ST

    def one(pages, open_page, *, track=None, borrowed_from=None, tick=None):
        for k in range(len(pages)):
            tick(k + 1, len(pages))
        return {}
    monkeypatch.setattr(ST, "run_track", one)
    told = []
    pages = [{"sheet_number": f"S-10{k}", "page_id": str(k)} for k in range(3)]
    ST.run_tracks([("filed", pages), ("owner", pages[:2])], None, tick=lambda d, t: told.append((d, t)))
    assert told == [(k, 5) for k in range(1, 6)]
