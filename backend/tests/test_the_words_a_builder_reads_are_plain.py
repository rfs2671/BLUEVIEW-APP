"""THE WORDS ON THE SCREENS AND THE SHEETS (2026-12-26): what an old superintendent stumbled on. A tag said twice, a legend's own dash,
"1 tags", "2 sheets on 2 sheets", "sheet the structural plans", a sentence that ends in two stops, "None" for a number not known."""
from __future__ import annotations

import os
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

from lib import plan_column_questions as CQ  # noqa: E402
from lib import plan_set_health as H  # noqa: E402
from lib import plan_spot_questions as SQ  # noqa: E402
from lib import plan_takeoff_plain as P  # noqa: E402
from lib import plan_takeoff_trades as TT  # noqa: E402


@pytest.mark.parametrize("tag,says,want", [
    ("3", "type 3, not in the legend's types", "not in the legend's types"), ("P3", "- MOLD RESIST.", "MOLD RESIST"),
    ("P2", 'PROPOSED 4" UNRATED PROPOSED 4" UNRATED', 'PROPOSED 4" UNRATED'), ("S1", "S1: CONC. WALL", "CONC. WALL"),
    ("1", "type 1", ""), ("2", "", ""), ("2", None, ""),
    # words that only begin like the tag are the legend's own
    ("2", '2 1/2" METAL STUD', '2 1/2" METAL STUD'), ("2", "2 HOUR WALL", "2 HOUR WALL"), ("3", "type 3A wall", "type 3A wall"),
    ("4", "FIRE RATED, SEE 4/A-500", "FIRE RATED, SEE 4/A-500")])
def test_a_legend_entry_is_said_once(tag, says, want):
    from lib.plan_words import entry_words
    assert entry_words(tag, says) == want


def test_no_word_of_an_entry_is_lost():
    from lib.plan_words import entry_words
    rng, W = random.Random(5), ["METAL", "STUD", "BOARD", '5/8"', "TYPE", "X", "FURRING", "CMU", "RATED", "1", "HOUR"]
    for _ in range(400):
        words = [rng.choice(W) for _ in range(rng.randint(1, 9))]
        got = entry_words("P9", rng.choice(["", "- ", "P9: ", "type P9, "]) + " ".join(words) + rng.choice(["", ".", " -"]))
        assert set(got.split()) == set(words), (words, got)


def test_several_columns_are_asked_as_several():
    assert "it is a column" in CQ.BUTTONS[CQ.YES] and "they" in CQ.BUTTONS_MANY[CQ.YES] and "they" in CQ.BUTTONS_MANY[CQ.NO]
    assert set(CQ.BUTTONS) == set(CQ.BUTTONS_MANY)


@pytest.mark.parametrize("title,want", [("1st PROPOSED FLOOR PLAN", "1st floor"), ("PROPOSED 2nd FLOOR PLAN", "2nd floor"), ("PROPOSED THIRD FLOOR PLAN", "third floor"),
                                        ("Second Floor Plan", "Second Floor"), ("PROPOSED ROOF PLAN", "roof")])
def test_a_floors_name(title, want):
    assert SQ.floor_name(title, "A-1") == want


@pytest.mark.parametrize("sheets,want", [(["A-1"], "sheet A-1"), (["A-1", "A-2"], "sheets A-1 and A-2"), (["A-1", "A-2", "A-2", "A-3"], "sheets A-1, A-2 and A-3")])
def test_sheets_are_named_in_the_plural(sheets, want):
    assert P._sheets_said(sheets) == want


def test_a_line_about_the_structural_plans_is_no_sheet_and_no_name_is_said_twice():
    items = [{"kind": H.SHEET_NOT_READ, "sheet": "the structural plans", "track": None, "subject": "gap S plans", "file": None, "reason": "no plan", "floors": ["1"],
              "structural": True, "trades": ["S"], "own": ["S"], "can_hold": True, "detail": "No structural plan is used for floor 1: what is there is not counted"},
             {"kind": H.SHEET_NOT_READ, "sheet": "M-203.00", "track": None, "subject": "floors x p1", "file": "x", "reason": "the floors drawn on it", "floors": [],
              "structural": False, "trades": ["M"], "own": ["M"], "can_hold": True, "detail": "M-203.00: the floors drawn on this sheet could not be told apart"}]
    got = [(n["what"], n["why"]) for n in H.add_to_clash({"not_checked": []}, items)["not_checked"]]
    assert ("the structural plans", "No structural plan is used for floor 1: what is there is not counted") in got
    assert not [1 for what, why in got if what.startswith("sheet the") or why.startswith(what.replace("sheet ", ""))], got


def test_a_number_not_known_is_not_said():
    assert "None" not in TT._reg_text({"margin": None, "anchors": 340}) and "margin 0.5" in TT._reg_text({"margin": 0.5, "anchors": 3})


def test_a_room_label_the_drawing_breaks_is_no_half_sentence(monkeypatch):
    from lib import plan_clash_symbols as Y
    for label, want in (("ELECTRIC FURNACES AND", "Electric furnaces"), ("KITCHEN", "Kitchen"), ("BATH &", "Bath")):
        monkeypatch.setattr(Y, "_rooms", lambda ctx, pid, label=label: [{"x": 0, "y": 0, "text": label}])
        assert Y._near(None, "p", 0, 0, 1.0) == want


def test_a_note_never_ends_in_two_stops():
    class Page:
        rows = [P.Item("filed", "Equipment", "PTACs", 3.0, "ea", True, "", (("1", 3.0),), caveat=c) for c in ("Check it against the drawing.", "one door")]
    assert P.caveat_said("The size is 3'-0\". Check it against the drawing.; Another one.") == "The size is 3'-0\". Check it against the drawing. Another one."
    said = P.floor_notes(Page, "filed")
    assert len(said) == 2 and all(x.endswith(".") and not x.endswith("..") for x in said), said


def test_a_warning_in_the_two_lists_ends_in_one_stop(monkeypatch):
    """The yellow lines of the workbook and of the printed list."""
    from openpyxl import Workbook
    from lib import plan_takeoff_export as X
    row = P.Item("filed", "Equipment", "PTACs", 3.0, "ea", True, "", (("1", 3.0),), caveat="Placement not proven; the list was read from a picture. Check it.")
    page = P.Plain([row], [], None)
    monkeypatch.setattr(P, "plain", lambda *a, **k: page)
    wb = Workbook()
    X._write_plain(wb, X.Takeoff([], []), "job", "today", None)
    cells = [str(c) for ws in wb for r in ws.iter_rows(values_only=True) for c in r if c]
    for said in (" ".join(cells), P.html(page)):
        assert "Check it." in said and "Check it.." not in said


def test_a_long_reason_is_never_cut_inside_a_part():
    long = "not located: the arrow points at no pipe circle; nearest pipe circle's rim 7.6pt from the tip of the arrow"
    assert TT._short(long) == "not located: the arrow points at no pipe circle"
    assert TT._short("one short reason") == "one short reason"
    words = "the " + "word " * 30
    got = TT._short(words)
    assert got.endswith("word ...") and len(got) <= 95


def test_a_floor_is_never_shown_by_the_programs_own_name_for_it():
    from openpyxl import Workbook
    from lib import plan_words as W
    for raw, want in (("FLOOR_1", "Floor 1"), ("FLOORS_5_TO_7", "Floors 5 to 7"), ("ELEVATOR_BULKHEAD", "Elevator bulkhead"), ("SUB_CELLAR", "Sub-cellar"),
                      ("the tag on FLOOR_12, and on STAIR_BULKHEAD.", "the tag on floor 12, and on stair bulkhead."), ("Type FLOOR_FINISH", "Type FLOOR_FINISH")):
        assert W.plain_text(raw) == want
    wb = Workbook()
    wb.active.append(["FLOOR_1", "Doors", 3])
    wb.active.append(["JOB FLOOR_1", "FLOOR_1 plan.pdf", None])
    W.clean_workbook(wb, "", keep=["JOB FLOOR_1"])
    got = [[c.value for c in r] for r in wb.active.iter_rows(max_row=2)]
    assert got[0][:2] == ["Floor 1", "Doors"] and got[1][:2] == ["JOB FLOOR_1", "FLOOR_1 plan.pdf"]      # a person's own names stay
