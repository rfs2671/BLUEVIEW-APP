"""A note with the size of a duct or a pipe and a word or a sign of direction is never dropped: it is a riser at its place, or it is listed with its words. The
general notes of a sheet stay out."""
from __future__ import annotations

import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_sleeve_duct_and_riser_holes as U  # noqa: E402
from lib import plan_duct_marks as D  # noqa: E402

UP, DN = "up", "down"


@pytest.mark.parametrize("lines, says", [
    (['6"Ø DRYER EXH', "FROM APT. 2R UP"], [(UP, (6,))]), (["12X8 UP TO 2R"], [(UP, (12, 8))]), (['4" STANDPIPE', "IN STAIR 2R UP"], [(UP, (4,))]), (["12X8 U.P."], [(UP, (12, 8))]),
    (["12X8 U.P./D.N."], [(UP, (12, 8)), (DN, (12, 8))]), (["12X8 \u2191"], [(UP, (12, 8))]), (["12X8 \u2193"], [(DN, (12, 8))]), (["12X8 TO ROOF"], [(UP, (12, 8))]), (["12X8 UP TO ROOF"], [(UP, (12, 8))]),
    (["12X8 UPWARD"], [(UP, (12, 8))]), (["12X8 DOWNWARDS"], [(DN, (12, 8))]), (['2-1/2" UP'], [(UP, (2.5,))])])
def test_a_direction_in_other_words_or_beside_an_apartment_2r_is_read(lines, says):
    got = D.parse(lines)
    assert got and [(s["way"], tuple(s["size"])) for s in got["says"]] == says and got["count"] == 1


@pytest.mark.parametrize("lines", [["UP 16R"], ['UP 17R 7"'], ['UP 16R @ 7 1/2"'], ["DN 12R 11T"], ['4" SAN TO ROOF DRAIN'], ["GAS TO ROOF"]])
def test_the_steps_of_a_stair_and_a_drain_of_the_roof_are_no_riser_that_goes_up(lines):
    assert D.parse(lines) is None


@pytest.mark.parametrize("text, n, size", [("2-12X8 UP", 2, (12, 8)), ("(2) 12X8 UP", 2, (12, 8)), ('2-6"\u00d8 UP', 2, (6,)), ('3 - 6"\u00d8 UP', 3, (6,)), ('2-1 1/2" UP', 2, (1.5,)), ('2-1/2" UP', 1, (2.5,)), ("22X8 UP", 1, (22, 8))])
def test_a_note_says_how_many_of_its_size_there_are(text, n, size):
    got = D.parse([text])
    assert got["count"] == n and got["says"][0]["size"] == size


def _page(lines, lead, trade=True, high=6.0):
    pg = U.Page()
    pg.box(300, 340, 12 * U.PPI, 8 * U.PPI, cross=2) if trade else pg.ring(300, 340, 3 * U.PPI)
    pg.box(700, 500, 10 * U.PPI, 10 * U.PPI, cross=2)
    pg.note(740, 460, ["10X10 UP/DN"], to=((700, 500), 5 * U.PPI + 0.5))
    pg.note(340, 300, lines, to=((300, 340), (4 if trade else 3) * U.PPI + 0.5) if lead else None, high=high)
    return D.read(pg, trade)


def test_the_second_of_two_ducts_in_one_note_is_listed_by_the_floor_when_its_arrow_ends_at_one():
    sheets = []
    for f in "123":
        g = _page(["2-12X8 UP/DN"], True)
        sheets.append(dict(U.sheet(f), marks=g["marks"], lost=g["lost"], boxes=g["boxes"], rings=g["rings"]))
    two = U.floors(sheets)["2"]
    assert [r["size"]["text"] for r in two["ducts"]].count("12 x 8 in") == 1
    assert any("names one more duct" in t and "12 x 8 in" in t for t in U.reasons(two))


#: words of a note at a riser that say no size and no direction
WORDS = ["KITCHEN EXHAUST", "TOILET EXHAUST", "DRYER EXH.", "SUPPLY AIR DUCT", "FROM APT. 2R", "APARTMENT 3R", "WITH FIRE DAMPER", "AND ACCESS DOOR", "IN STAIR 2R", "IN RATED SHAFT", "CONNECT TO FAN ABOVE", "TYPICAL FOR THIS LINE",
         "INSULATED AS SPECIFIED", "COORDINATE WITH FRAMING", "LAUNDRY ROOM"]


@pytest.mark.parametrize("seed", range(40))
def test_no_note_with_a_size_and_a_direction_is_dropped_however_it_is_written(seed):
    r = random.Random(seed)
    for _ in range(3):
        trade = r.random() < 0.7
        size = r.choice(["12X8", '14"X6"', '8"\u00d8', "2-12X8", "(2) 10X6"]) if trade else r.choice(['4" STANDPIPE', '2 1/2" SPR.', '6" FS'])
        way = r.choice(["UP", "DN", "UP/DN", "U.P.", "D.N.", "UPWARD", "DOWN", "TO ROOF", "\u2191", "\u2193", "RISER UP"])
        said = r.sample(WORDS, r.randint(0, 9))
        k = r.randint(0, len(said))
        words = [size, *said[:k], way, *said[k:]]
        lines, wide = [""], r.choice([14, 24, 44, 90])
        for w in words:
            if lines[-1] and len(lines[-1]) + len(w) + 1 > wide:
                lines.append("")
            lines[-1] = (lines[-1] + " " + w).strip()
        g = _page(lines, r.random() < 0.5, trade)
        got = [m for m in g["marks"] + g["lost"] if any(size.split(" ")[-1].split("-")[-1] in t or size.split(" ")[0] in t for t in m["lines"])]
        assert got, (lines, trade)


def test_the_general_notes_of_a_sheet_are_not_listed_as_risers():
    pg = U.Page()
    pg.note(740, 460, ["10X10 UP/DN"], to=((700, 500), 5 * U.PPI + 0.5))
    pg.box(700, 500, 10 * U.PPI, 10 * U.PPI, cross=2)
    pg.note(900, 100, ["GENERAL NOTES:", "1. ALL DUCTS SHALL BE GALVANIZED STEEL OF THE GAUGE IN THE CODE.", "2. RUN THE 12X8 KITCHEN EXHAUST DUCT UP TO THE ROOF AND PROVIDE A FAN WITH CURB.",
                       "3. DRYER EXHAUST IS 4\" ROUND AND GOES UP THROUGH THE ROOF WITH A CAP.", "4. PROVIDE FIRE DAMPERS WHERE DUCTS PASS A RATED SHAFT WALL.", "5. SUPPORT DUCTS EVERY 8 FEET AND AT EACH TURN."], high=5.0)
    g = D.read(pg, True)
    assert not [m for m in g["lost"] if any("ROOF" in t for t in m["lines"])]


def test_a_long_note_that_speaks_of_the_notes_is_still_a_note_of_a_riser():
    for lines in (["12X8 KITCHEN EXHAUST DUCT UP IN RATED SHAFT, SEE GENERAL NOTES"], ["12X8 UP", "SEE NOTES"], ["12X8 KITCHEN", "EXHAUST DUCT", "FROM", "APARTMENT", "2R", "IN RATED", "SHAFT", "WITH FIRE", "DAMPER", "UP", "SEE NOTES"]):
        assert [m for m in _page(lines, False)["lost"] if m["lines"][0].startswith("12X8")], lines


@pytest.mark.parametrize("line, kept", [
    ("PROVIDE FLEXIBLE CONNECTIONS AT DUCTWORK OF 12X8 AND LARGER DOWN TO THE FIRST ELBOW", False), ("INSULATE ALL DUCTS OVER 12X8 UP TO THE ROOF", False), ("LINE DUCTS LARGER THAN 12X8 DOWN TO THE FAN", False),
    ("12X8 EXHAUST DUCT DOWN TO THE FIRST ELBOW, INSULATE ALL DUCTS OVER 18X12", True), ("PROVIDE A 12X8 DUCT UP TO THE FAN", True), ("12X8 DUCT UP TO LARGER DUCT", True), ("12X8 OVER DOOR UP", True)])
def test_the_size_of_a_class_of_ducts_is_no_ducts_own(line, kept):
    got = _page([line], False)
    assert any(line in m["lines"] for m in got["marks"] + got["lost"]) is kept


def test_a_specification_that_has_a_size_here_and_a_direction_there_is_no_note_of_a_riser():
    text = ["AREA OF APPLICATION SHALL INCLUDE ALL SPRINKLERS WITHIN A", "COMPARTMENT, UP TO A MAXIMUM OF FOUR SPRINKLERS THAT", "REQUIRES THE GREATEST HYDRAULIC DEMAND.", "MAXIMUM COVERAGE PER SPRINKLER 256 SQ.FT.", 'K FACTOR 4.90 FOR A 1/2" ORIFICE.']
    assert not _page(text, False, trade=False)["lost"]
    assert _page(["12X8 KITCHEN EXHAUST UP IN SHAFT.", "THE ENCLOSURE SHALL BE RATED."], False)["lost"]
