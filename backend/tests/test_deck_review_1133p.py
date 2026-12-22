"""The exact forms that mark a number (ruled 2026-12-22): each both ways. A note is uncounted only when ALL its numbers are marked."""
from __future__ import annotations

import pytest

from lib import plan_deck_height as dh


def numbers(text, sheet="S-501", title="TYPICAL CONCRETE DETAILS", tokens=("*",)):
    return dh._note_numbers({"full": text, "sheet": sheet, "title": title, "tokens": list(tokens)}, ("S", "A"))


MARKED = ["BARS SHALL BE 90° HOOKED", "BEND 45DEG AT SLAB", "REFER TO ACI 318-14 FOR SLAB", "ASTM A615 SLAB REBAR", "AISC 360 SLAB",
          "NYC BC 1905.2 SLAB", "SLAB PER BC 1905", "SLAB SECTION 3", "SLAB TABLE 8.7", "SEE FIG 2 FOR SLAB", "SLAB DETAIL 4",
          "SLAB PER 8.7.4.1.3", "ANGLE AT SLAB EDGE 3 S-501", "ANGLE AT SLAB EDGE 12 S-501.00", "EXTEND SLAB REINF. D/2", "SLAB SPAN L/4",
          'SLAB #5@12" 0.C.', "SLAB #5@12 0.C.", "T/SLAB +10'-8\"", "T/SLAB EL. -0'-2\""]


@pytest.mark.parametrize("text", MARKED)
def test_the_exact_form_is_marked(text):
    assert numbers(text) == [], (text, numbers(text))


NOT_MARKED = ['BEND 90 SLAB', "SLAB 90 DEGRADE", "SLAB 318-14", "SLAB 14 ACI", "SLAB 8.7", "SLAB TABLE 8\"", "SLAB DETAIL 10 INCHES",
              "SLAB 10 S-202", "SLAB 100 S-501", "EXTEND D/12 SLAB", "SLAB AB/2", "SLAB 0.C.", "SLAB 12 0.C.", "T/SLAB 10\"", "T/SLAB +10",
              "T/SLAB +10\"", "IN CONCRETE SLAB TYPICAL STUD S-501 3", 'STAIR REINFORCEMENT FOR SLAB t=7"', "BARS 90° HOOKED IN 10 SLAB"]


@pytest.mark.parametrize("text", NOT_MARKED)
def test_anything_else_keeps_the_whole_note_counted(text):
    assert numbers(text) != [], text


@pytest.mark.parametrize("sheet,title,tokens", [("S-202", "3RD FLOOR FRAMING PLAN", ["FLOOR_3"]), ("S-501", "FRAMING PLAN", ["*"]),
                                                ("S-503", "TYPICAL CONCRETE DETAILS", ["*"])])
def test_a_bubble_needs_a_general_or_details_sheet_and_that_sheets_own_number(sheet, title, tokens):
    assert numbers("SLAB AT EDGE 3 S-501" if sheet == "S-503" else f"SLAB 10 {sheet}", sheet, title, tokens) != []


def test_the_source_notes_own_callout_is_not_a_second_number_and_the_ask_says_to_read_the_picture():
    from tests.test_deck_review_1133g import Job, rec
    for text in ['SLAB THICKNESS AT FLOOR, U.O.N.: 8" 1 S-202.00', '5. SLAB THICKNESS AT FLOOR, U.O.N.: 8"']:
        j = Job().build([rec("S-202", "2ND FLOOR FRAMING PLAN", text, "S-202")])
        pq = j.screen()[0]
        assert pq["notes"] == [] and pq["also_notes"] == [], (text, pq["notes"], pq["also_notes"])
