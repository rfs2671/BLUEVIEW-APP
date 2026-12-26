"""WHAT ELSE A STRUCTURAL SHEET'S NOTES MEASURE IS NAMED AS WHAT IT IS (2026-12-26; lib.plan_deck_height).

A framing plan prints "SLAB SHALL BE n" THICK" and, beside it, the elevation of the slab's top; the general notes print the
concrete over the bars, an equipment pad, a conduit's distance from a column; a details sheet prints the slab of the stair.
None of them is a thickness of the floor, and each held the floors' question open as "a slab note that could not be read".
Each is known by its own whole printed form and by nothing looser: put a thickness anywhere beside it and the note is asked
about as before.
"""
from __future__ import annotations

import os
import random
import sys
from fractions import Fraction
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

from lib import plan_deck_height as dh  # noqa: E402

OTHER = [
    "1. TOP OF SLAB ELEVATION {a}.39' NAVD88, U.O.N. ON PLAN.",
    "TOP OF SLAB EL. +{a}.5' NAVD 88",
    '7. MINIMUM CONCRETE COVER FOR REINFORCING STEEL SHALL BE 3/4" FOR SLABS, 1-1/2" FOR BEAMS AND {c}" FOR WALLS. ALL CONCRETE EXPOSED TO '
    'WEATHER SHALL HAVE MINIMUM CONCRETE COVER OF {c}" FOR BARS LARGER THAN #5, 1-1/2" FOR #5 BARS OR SMALLER, AND 3" FOR ALL CONCRETE '
    'PLACED AGAINST EARTH.',
    '20. PROVIDE PADS FOR MECHANICAL EQUIPMENT. PAD SHALL BE {c}" MIN. IN THICKNESS AND SHALL BE REINFORCED WITH A 6 X 6- W1.4 X W1.4 WWF '
    '1" FROM TOP OF PAD.',
    '15. CONDUITS PLACED IN SLAB SHALL NOT BE SPACED CLOSER THAN 3 X DIAMETER NOR HAVE A DIAMETER LARGER THAN 1/3 OF SLAB THICKNESS. '
    'NO CONDUITS SHALL BE PLACED IN SLAB WITHIN {n}" OF COLUMN FACE.',
    'MIN. 1/2" THICK X {c}" BRG. PLATE, WIDTH TO BE EQUAL TO BEAM FLANGE WIDTH + 2" ON EA. SIDE',
    '1. OMIT ADDED BARS WHERE EACH DIMENSION OF OPENING IS {n}" OR LESS. RUN NORMAL SLAB REINF. BY SIDE OF OPNG.',
    '(1)-#5X4\'-0" EA. CORNER OF OPNG. AT MIDDLE OF SLAB. OMIT CORNER BARS FOR OPNG. LESS THAN 250MM.',
    'STAIR SLAB THICK. & REINF. FOR DIFF. NO. OF TREADS | SIZE | SPACING | {n} | 8" | #5 | 12" O.C.',
    "{n} \u2014 STAIR SLAB THICK. & REINF. FOR DIFF. NO. OF TREADS",
]
#: a thickness of a slab, as a drawing may print it
THICK = ['{n}" THK. SLAB', 'SLAB {n}" THICK', 'SLAB SHALL BE {n}" THICK', 'SLAB THICKNESS AT CORE: {n}"', '{n}" CONCRETE SLAB', 'SLAB THICKNESS: {n}"']


def fill(rng, t):
    return t.format(a=rng.randint(7, 99), c=rng.choice([1, 2, 4]), n=rng.choice([10, 11, 12, 14]))


@pytest.mark.parametrize("text", OTHER)
def test_it_is_not_a_figure_of_the_slab(text):
    rng = random.Random(3)
    for _ in range(20):
        assert dh.account_text(fill(rng, text))[0] == "non_figure", text


def test_a_thickness_beside_it_is_still_asked_about():
    rng = random.Random(26)
    for _ in range(4000):
        a, b = fill(rng, rng.choice(OTHER)), rng.choice(THICK).format(n=rng.choice([6, 7, 8, 9, 10]))
        text = rng.choice([a + " " + b, a + " | " + b, b + ". " + a, a + " " + b + "."])
        assert dh.account_text(text)[0] == "figure", text


@pytest.mark.parametrize("text", [
    'SLAB 8" FOR WALLS', 'SLAB SHALL BE 8" WITH CONCRETE COVER', 'CONCRETE COVER 8" SLAB', 'PAD 4" THICK', 'SLAB SHALL BE 4" MIN. IN THICKNESS',
    '8" THICK FLAT PLATE', '8" THICK PLATE', 'SLAB ELEVATION 8" THICK', '1/3 OF SLAB THICKNESS: 8"', 'STAIR SLAB THICK. 8" FLOOR SLAB 8"',
    'STAIR SLAB THICK. & REINF. | 8" | FLOOR SLAB 10"', 'SLAB 8" AT OPENING', "TOP OF SLAB 36.39' SLAB 8\" THK", 'SLAB 8" MIN. CONCRETE COVER OF 1" FOR BARS',
])
def test_the_forms_are_whole_or_nothing(text):
    assert dh.account_text(text)[0] == "figure", text


def row(sheet, title, quote, page, **more):
    return {"sheet_number": sheet, "sheet_title": title, "quote": quote, "page_id": page, "record_type": "note", "tier": "text_layer",
            "file_id": "f", "file_hash": "h", "page_number": 1, "bbox": [100, 100, 300, 112], **more}


LEVELS = {"sheet": "A-300", "intervals": [
    {"from": "FIRST FLOOR", "to": "SECOND FLOOR", "from_token": "FLOOR_1", "to_token": "FLOOR_2", "inches": Fraction(120), "text": "10'-0\""},
    {"from": "SECOND FLOOR", "to": "ROOF", "from_token": "FLOOR_2", "to_token": "ROOF", "inches": Fraction(120), "text": "10'-0\""}]}
TYPES = [{"sheet": "A-900", "title": "PARTITION", "tags": ["2"], "page_id": "w", "file_id": "f", "file_hash": "h", "page_number": 9}]


def asks(rows, levels=LEVELS):
    facts, unscoped = dh.slab_facts_ex(rows, storeys=[iv["to_token"] for iv in levels["intervals"]])[:2]
    unread = dh.unread_structural([], facts, rows, unscoped=unscoped)
    built = dh.build_questions("p", levels, facts, TYPES, unread=unread, texts=dh.slab_texts(rows))
    return [dh.person_question(q, {}, i, 1) for i, q in enumerate(dh.plan_asks("p", built["questions"], {})["asks"], 1)]


def floors(*rest):
    out = [row("S-101", "2ND FLOOR FRAMING PLAN", '2. SLAB SHALL BE 8" THICK U.O.N.', "p1"), row("S-102", "ROOF FRAMING PLAN", '2. SLAB SHALL BE 8" THICK U.O.N.', "p2")]
    return out + [row(*x) for x in rest]


def test_the_question_is_filled_in_with_the_figure_every_plan_prints():
    rng = random.Random(9)
    rest = [("S-101", "2ND FLOOR FRAMING PLAN", "1. TOP OF SLAB ELEVATION 36.39' NAVD88, U.O.N. ON PLAN.", "p1"),
            ("S-102", "ROOF FRAMING PLAN", "1. TOP OF SLAB ELEVATION 46.39' NAVD88, U.O.N. ON PLAN.", "p2")]
    rest += [("S-002", "GENERAL NOTES", fill(rng, t), "p3") for t in OTHER[2:6]] + [("S-403", "TYPICAL CONCRETE DETAILS", fill(rng, t), "p4") for t in OTHER[6:]]
    got = asks(floors(*rest))
    assert len(got) == 1
    assert got[0]["proposal"] and got[0]["options"][0]["label"] == 'Yes, 8" slab'
    assert [p["sheet"] for p in got[0]["pictures"]] == ["S-101", "S-102"]
    assert got[0]["notes_line"] == ""                     # (neither the elevation nor the note's own number is another figure)


def test_a_real_second_thickness_still_opens_the_question():
    got = asks(floors(("S-002", "GENERAL NOTES", '9. SLAB SHALL BE 10" THICK AT CORRIDORS.', "p3")))
    assert got and not any(q["proposal"] for q in got)


def test_a_person_looks_at_three_pictures_at_most():
    names = ["2ND", "3RD", "4TH", "5TH", "6TH"]
    ivs = [{"from": f"L{i}", "to": f"L{i + 1}", "from_token": f"FLOOR_{i}", "to_token": f"FLOOR_{i + 1}", "inches": Fraction(120), "text": "10'-0\""} for i in range(1, 6)]
    rows = [row(f"S-10{i}", f"{n} FLOOR FRAMING PLAN", 'SLAB THICKNESS AT FLOOR, U.O.N.: 8"', f"p{i}") for i, n in enumerate(names, 1)]
    q, = asks(rows, {"sheet": "A-300", "intervals": ivs})
    assert [p["sheet"] for p in q["pictures"]] == ["S-101", "S-102", "S-103"]
    assert "S-104 and S-105" in q["help"]                 # what is not pictured is said
    # an ask: what was read, what was not
    rows += [row(f"S-40{i}", "TYPICAL DETAILS", f'{n}" THK. SLAB AT CORE', f"d{i}") for i, n in enumerate((9, 10, 11, 12), 1)]
    for q in asks(rows, {"sheet": "A-300", "intervals": ivs}):
        assert len(q["pictures"]) <= dh.MAX_PICTURES
        assert {"slab", "unread"} == {p["part"] for p in q["pictures"]}


def words(*lines):
    """(text, x0, y0, x1, y1) of each word of lines printed one under another."""
    out = []
    for i, line in enumerate(lines):
        x = 100.0
        for w in line.split():
            out.append((w, x, 100.0 + 16 * i, x + 6 * len(w), 110.0 + 16 * i))
            x += 6 * len(w) + 4
    return out


def test_the_box_is_on_the_note_and_not_on_the_line_above():
    b = words("1. TOP OF SLAB ELEVATION 36.39' NAVD88, U.O.N. ON PLAN.", '2. SLAB SHALL BE 8" THICK U.O.N.', '3. TYPICAL SLAB REINFORCING SHALL BE #5 @12" O.C.')
    hit = dh.find_words(b, 'SLAB SHALL BE 8" THICK U.O.N.', ["SLAB", "SHALL", "THICK"])
    assert (hit[1], hit[3]) == (116.0, 126.0)


def test_a_drawings_scale_is_never_boxed_as_a_length():
    assert dh.find_words(words("SCALE: 1/4\" = 1'-0\""), "1'-0\"") is None
    b = words("SCALE: 1/4\" = 1'-0\"", "ROOF", "1'-0\"")
    assert dh.find_words(b, "1'-0\"")[1] == 132.0
