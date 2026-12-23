"""A title is every line of its cell, whatever the line's size or spacing, or it is said not to be read. Invented layouts."""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "test")

from lib import plan_sheet_roles as roles  # noqa: E402
from lib import plan_title_block as tb  # noqa: E402


def L(t, x, y, size=10, d="ltr"):
    return (t, x, y, x + len(t) * size * 0.55, y + size, d)


def page(words):
    return {"w": 2592.0, "h": 1728.0, "lines": tb.lines_from_words(words)}


def block(num, title, label="SHEET TITLE:", extra=()):
    """title: [(text, y, size)]."""
    return page([L(label, 2300, 1450, 9)] + [L(t, 2300, y, s) for t, y, s in title]
                + [L("SHEET NO:", 2300, 1620, 9), L(num, 2300, 1640, 36)] + list(extra))


def other(num="A-102", t="3RD FLOOR PLAN"):
    return block(num, [(t, 1475, 18)])


def read(*pages):
    r = tb.read_set(list(pages))
    return [tb.page_fields(r[k], None, None) for k in sorted(r)]


@pytest.mark.parametrize("lines,want", [
    ([("2ND FLOOR", 1475, 18), ("DEMOLITION PLAN", 1525, 18)], "2ND FLOOR DEMOLITION PLAN"),        # wide line spacing
    ([("BUILDING B", 1475, 12), ("2ND FLOOR PLAN", 1495, 20)], "BUILDING B 2ND FLOOR PLAN"),        # two sizes
    ([("ENLARGED", 1475, 12), ("2ND FLOOR PLAN", 1495, 20)], "ENLARGED 2ND FLOOR PLAN"),
    ([("2ND FLOOR", 1475, 20), ("REFLECTED CEILING PLAN", 1497, 13)], "2ND FLOOR REFLECTED CEILING PLAN"),
    ([("1ST FLOOR", 1470, 18), ("FIRE ALARM PLANS", 1496, 30)], "1ST FLOOR FIRE ALARM PLANS"),     # small line over a big one
    ([("RISER", 1470, 18), ("FIRE ALARM PLANS", 1496, 30)], "RISER FIRE ALARM PLANS"),
    ([("CELLAR PLAN &", 1475, 18), ("1ST FLOOR PLAN", 1499, 18)], "CELLAR PLAN & 1ST FLOOR PLAN"),
])
def test_every_line_of_the_cell_is_the_title(lines, want):
    got = read(block("A-101", lines), other())[0]
    assert (got["sheet_title"], got["title_read"]["status"]) == (want, "single")


@pytest.mark.parametrize("title", [f"{n} FLOOR" for n in ("1ST", "2ND", "3RD", "4TH", "5TH", "6TH", "7TH", "8TH", "9TH", "10TH")])
def test_a_floor_line_over_a_bigger_line_is_never_cut_to_the_floor(title):
    got = read(block("FA-004", [(title, 1470, 18), ("FIRE ALARM PLANS", 1496, 30)], label="TITLE :"), other("FA-005"))[0]
    assert got["sheet_title"] == f"{title} FIRE ALARM PLANS"


def test_revision_text_is_never_a_title():
    rev = [L("TITLE", 2300, 200, 9), L("REVISED PER DOB OBJECTIONS", 2300, 215, 9)]
    got = read(block("A-101", [("1ST FLOOR PLAN", 1475, 18)], extra=rev), other("A-102", "2ND FLOOR PLAN"))[0]
    assert got["sheet_title"] == "1ST FLOOR PLAN"


def test_a_line_that_cannot_be_read_makes_the_title_not_read_and_the_sheet_no_floor_plan():
    got = read(block("A-101", [("2ND FLOOR PLAN", 1475, 20), ("(cid:9)(cid:4)(cid:7)", 1500, 20)]), other())[0]
    assert got["title_read"]["status"] == tb.PARTIAL
    row = {"sheet_number": got["sheet_number"], "sheet_title": got["sheet_title"]}
    info = roles.classify_sheet(row)
    assert info["plan"] is False and info["levels"] == []


def test_a_line_at_the_side_of_the_cell_is_part_of_the_title_too():
    got = read(block("A-101", [("2ND FLOOR PLAN", 1475, 20)], extra=[L("PART B", 2520, 1477, 10)]), other())[0]
    assert got["sheet_title"] == "2ND FLOOR PLAN PART B"


#: the two layouts that were cut: a fire-alarm set's small first line over a big second one, and two-line riser titles
FIRE_ALARM = ["NOTES, LEGEND, DETAILS & RISER DIAGRAM", "RISER", "2ND-6TH FLOOR"] + [
    f"{n} FLOOR" for n in ("1ST", "2ND", "3RD", "4TH", "5TH", "6TH", "7TH", "8TH", "9TH", "10TH")] + ["ROOF & BULKHEAD"]
RISERS = [("DOMESTIC WATER RISER", f"DIAGRAM ({k} of 6)") for k in range(1, 7)] + [
    ("SANITARY RISER", "DIAGRAM"), ("STORM RISER", "DIAGRAM"), ("GAS RISER DIAGRAM", "(1 OF 2)"), ("GAS RISER DIAGRAM", "(2 OF 2)")]


def test_the_fire_alarm_sheets_keep_both_lines():
    pages = [block(f"FA-{k:03d}", [(first, 1470, 18), ("FIRE ALARM PLANS", 1496, 30)], label="TITLE :")
             for k, first in enumerate(FIRE_ALARM, 1)]
    assert [g["sheet_title"] for g in read(*pages)] == [f"{t} FIRE ALARM PLANS" for t in FIRE_ALARM]


def test_the_riser_sheets_keep_both_lines():
    pages = [block(f"P-{300 + k}", [(a, 1470, 18), (b, 1492, 18)], label="DRAWING TITLE :") for k, (a, b) in enumerate(RISERS)]
    assert [g["sheet_title"] for g in read(*pages)] == [f"{a} {b}" for a, b in RISERS]


def test_without_a_label_the_lines_every_sheet_repeats_still_finish_the_title():
    pages = [page([L(a, 2300, 1400, 24), L("SPRINKLER SYSTEM", 2300, 1426, 24), L("PLANS", 2300, 1452, 24),
                   L("12 ELM STREET", 2300, 1300, 18), L("SP-00%d" % k, 2300, 1600, 36)])
             for k, a in enumerate(["1ST & 2ND FLOOR", "3RD & 4TH FLOOR", "5TH & 6TH FLOOR", "ROOF FLOOR"], 1)]
    assert read(*pages)[0]["sheet_title"] == "1ST & 2ND FLOOR SPRINKLER SYSTEM PLANS"


def test_an_approval_stamp_is_not_part_of_the_title():
    got = read(block("A-101", [("PLOT PLAN", 1475, 18), ("PE'S APPROVAL", 1500, 18)]), other())[0]
    assert got["sheet_title"] == "PLOT PLAN"
