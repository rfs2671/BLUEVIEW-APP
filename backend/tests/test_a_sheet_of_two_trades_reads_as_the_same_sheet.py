"""A sprinkler sheet stored as it prints itself, "SP/SD-004.00", is the sheet that was stored as "SD-004.00": whoever takes
its trade, its place among the sheets or its name out of a sentence gets the same from both."""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "test")

from lib import (dm_negative_claims, plan_clash_floors, plan_clash_pages, plan_clash_titles, plan_columns_by_mark, plan_deck_height,  # noqa: E402
                 plan_electric_sheets, plan_floors_by_the_set, plan_mark_account, plan_model3d_systems, plan_only, plan_sheet_kind, plan_sleeve_ducts,
                 plan_sleeve_places, plan_sleeve_sheet, plan_sleeve_titles, plan_sources, plan_stacks, plan_takeoff_plain, sheet_index)

ONE, TWO = "SD-004.00", "SP/SD-004.00"


def same(x):
    """What was said of "SP/SD-004.00", with the name of the sheet as it was."""
    return eval(repr(x).replace("SP/SD", "SD"), {"__builtins__": {}, "frozenset": frozenset})


# ── whose sheet it is ──────────────────────────────────────────────────────

def pages(number):
    # the first two say whose they are; the SD of the others is a sprinkler's because theirs is
    return [{"_id": n, "page_id": n, "sheet_number": n, "sheet_title": t, "discipline": d}
            for n, t, d in ((number, "1ST FLOOR SPRINKLER PLAN", "SP"), (number.replace("004", "005"), "2ND FLOOR PLAN", "SP"), ("SD-006.00", "3RD FLOOR PLAN", ""), ("SD-007.00", "4TH FLOOR PLAN", ""))]


@pytest.mark.parametrize("read", [plan_sleeve_ducts.trade_sheets, plan_sleeve_places.other_sheets])
def test_the_sprinkler_sheets_without_the_word_in_their_title(read):
    one, two = read(pages(ONE)), read(pages(TWO))
    assert all(n in repr(two) for n in ("SP/SD-004.00", "SP/SD-005.00", "SD-006.00", "SD-007.00"))
    assert same(two) == one


@pytest.mark.parametrize("title", ["ONE LINE DIAGRAM", "PANEL SCHEDULE", "LIGHTING PLAN", ""])
def test_what_it_shows_of_electric(title):
    a, b = ({"sheet_number": n, "sheet_title": title, "discipline": "SP", "raw_text": "POWER RISER"} for n in (ONE, TWO))
    assert plan_electric_sheets.kind_of(a) == plan_electric_sheets.kind_of(b)
    assert title == "LIGHTING PLAN" or plan_electric_sheets.kind_of(b) is None


def test_a_page_whose_number_says_its_trade_is_no_unread_page():
    file = [{"_id": "f", "name": "F.pdf", "page_count": 2}]
    for number, left in (("SD-004.00", []), ("SP/SD-004.00", []), ("", ["page 2 of F.pdf"])):
        rows = [{"file_id": "f", "page_number": 1, "sheet_number": "A-101", "sheet_title": "1ST FLOOR PLAN"}, {"file_id": "f", "page_number": 2, "sheet_number": number, "raw_text": ""}]
        assert plan_electric_sheets.not_read(file, rows) == left


# ── its place among the sheets of its file ─────────────────────────────────

@pytest.mark.parametrize("read", [
    plan_sheet_kind.plan_number, plan_stacks._series, plan_columns_by_mark.sheet_ref, plan_columns_by_mark._whole_ref, plan_sources.sheet_key,
    plan_sources.track_sheet_key, sheet_index.sheet_key, lambda n: plan_floors_by_the_set._place({"sheet_number": n, "file_id": "f"}),
    lambda n: plan_deck_height.sheet_prefixes([n]), lambda n: plan_deck_height._own_bubbles('8" CONC. 4000 PSI. 1 SD-004', n)])
def test_its_number(read):
    assert read(TWO) == read(ONE) and read(ONE)
    assert read("SD-104.00") == read("SP/SD-104.00")


# ── its name in a sentence ─────────────────────────────────────────────────

SAID = [
    (plan_clash_pages.plain_reason, "{}: the drawing shows no pipe that could be followed"),
    (plan_clash_pages.plain_reason, "{} shows two plans of one floor"),
    (plan_clash_pages.plain_reason, "it contradicts its title: it stands beside {}"),
    (plan_clash_pages.plain_reason, "it contradicts its title: it stands between {0} and more and {0}"),
    (plan_clash_pages._first_no, "{} on A-101.00"),
    (lambda t: plan_clash_floors._gaps([{"not_checked": [t]}], 0, 0), "{}: the pipes on it, not checked"),
    (plan_model3d_systems._SHEET.findall, "{} names some, and where they pass the slab could not be proven"),
    (plan_sleeve_titles.title_refused, "{0}: the title of {0} ('2ND FLOOR AND MORE') does not say plainly which floor it is (two floors)"),
    (lambda t: plan_sleeve_sheet.in_plain_words({"not_placed": [{"reason": t}], "sheets_used": []})["not_placed"],
     "the plan could not be lined up with the architect's plan: {}: only one grid line was found"),
    (lambda t: plan_takeoff_plain._SHEET_RX.findall(t), "A-101.00, {}"),
    (dm_negative_claims.SHEET_RE.findall, "{} shows none"),
    (lambda t: dm_negative_claims.evidence([{"tool": sorted(dm_negative_claims.PLAN_TOOLS)[0], "result": t}])[0], "Sent the image of {}"),
    (lambda t: [m[1] for m in sheet_index._INLINE.findall(t)], "SEE 2/{}"),
    (lambda t: bool(plan_mark_account._SHEET_NO.match(t)), "{}"),
    (lambda t: plan_only.named_by([{"record_type": "note", "quote": "ROOF DRAIN", "sheet_number": t, "file_name": "a.pdf", "page_number": 1}], ("roof", "drain")), "{}"),
    (lambda t: plan_clash_titles.on_site_only([{"track": "filed", "sheets": t, "status": "flag"}],
                                              [{"record_type": "clash_line", "other_work": "existing", "track": "filed", "sheet": t.split(" on ")[0]}], "flag", "site"), "{} on A-101.00"),
]


@pytest.mark.parametrize("read,sentence", SAID, ids=[f"{i}" for i in range(len(SAID))])
def test_a_sentence_that_names_it(read, sentence):
    one, two = read(sentence.format(ONE)), read(sentence.format(TWO))
    assert same(two) == one
    text = repr(two)
    assert text.count("SP/") == text.count("SP/SD-") == text.count("SD-") and "sP/" not in text      # its first trade is never left behind, nor lost


def test_the_sheets_that_could_not_be_read_are_named_whole():
    raw = "sheets that could carry these symbols could not be read: SP/SD-104.00 (names 2 floors), SP/SD-105.00 (names 2 floors)"
    assert "SP/SD-104 and SP/SD-105" in plan_takeoff_plain.short_reason("Sprinklers", raw)


def test_a_detail_bubble_is_no_sheet_of_two_trades():
    assert plan_clash_pages._first_no("A/S-101.00") == "" and sheet_index._INLINE.search("A/S-101").groups() == ("A", "S-101")
