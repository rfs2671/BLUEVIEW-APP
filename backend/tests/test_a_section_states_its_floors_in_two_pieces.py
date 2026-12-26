"""A section that prints each level as its name over "EL. 36.93'", with the floor-to-floor and the drawn floor as dimension
strings: the architect's figures. The structural note "SLAB SHALL BE 8" THICK U.O.N." is read, and the architect's 12" floor is
a named figure beside it. Invented data, laid out as a section prints it."""
import os
import sys
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "test")

from lib import plan_deck_height as dh  # noqa: E402
from lib import plan_floor_to_floor as f2f  # noqa: E402


def row(quote, x, y, sheet="A-202.00", title="CROSS SECTION", page="sec", kind="text", n=0):
    return {"record_type": kind, "quote": quote, "bbox": [x, y, x + 50, y + 12], "page_id": page, "sheet_number": sheet,
            "sheet_title": title, "page_number": 1, "file_id": "f", "source": "text_layer", "tier": "text_layer", "ordinal": n}


def section(dims=("10'-0\"",) * 3, chain=("1'-0\"", "9'-0\"") * 3, gap=10.0):
    rows = []
    for i, name in enumerate(("FIRST FLOOR", "SECOND FLOOR", "THIRD FLOOR", "ROOF")):
        y = 1247 - 180 * i
        rows += [row(name, 598, y), row(f"EL. {26.93 + gap * i:.2f}'", 599, y + 15)]
    rows += [row(d, 945, 1158 - 180 * i) for i, d in enumerate(dims)]
    rows += [row(c, 962, 1169 - 90 * i) for i, c in enumerate(chain)]
    return rows


def test_name_over_elevation_is_a_level_mark_when_the_printed_dimensions_agree():
    lv = dh.derive_levels(section())
    assert [(i["from"], float(i["inches"])) for i in lv["intervals"]] == [("FIRST FLOOR", 120.0), ("SECOND FLOOR", 120.0), ("THIRD FLOOR", 120.0)]
    assert dh.derive_levels(section(dims=("9'-0\"",) * 3)) is None          # no printed dimension says 10'-0"
    assert f2f.page_marks([row("SECOND FLOOR", 598, 100), row("EL. 36.93'", 900, 115)]) == []   # not under its name


def test_the_drawn_floor_is_an_architects_figure_and_never_structural():
    rows = section()
    facts = dh.section_floor_facts(rows, dh.derive_levels(rows))
    assert [(f["inches"], f["sheet"], f["structural"], f["on_structural"]) for f in facts] == [(Fraction(12), "A-202.00", False, False)]
    assert sorted(facts[0]["slab_tokens"]) == ["FLOOR_2", "FLOOR_3", "ROOF"]
    assert dh.section_floor_facts(section(chain=("9'-0\"",) * 6), dh.derive_levels(section())) == []


def test_slab_shall_be_thick_uon_is_read_and_the_question_names_the_architects_figure():
    note = dict(row('2. SLAB SHALL BE 8" THICK U.O.N.', 100, 100, "S-101.00", "2ND FLOOR FRAMING PLAN", "s1", "note"), bbox=None)
    rows = section()
    lv = dh.derive_levels(rows)
    facts = dh.slab_facts([note]) + dh.section_floor_facts(rows, lv)
    assert [(float(f["inches"]), f["sheet"]) for f in facts if f["structural"]] == [(8.0, "S-101.00")]
    opts = dh.options_for(lv["intervals"][0], facts)
    assert {o["slab_in"] for o in opts} == {8.0, 12.0}
    assert dh.read_notes('SLAB SHALL BE 4000 PSI') == [] and not dh._NOTE_HEAD.search("SLAB SHALL BE 4000 PSI")


def test_the_sentence_note_is_retrieved():
    import re
    assert re.search(dh.retrieval_regex(), '2. SLAB SHALL BE 8" THICK U.O.N.', re.I)
