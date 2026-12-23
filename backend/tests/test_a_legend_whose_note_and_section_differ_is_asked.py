"""A LEGEND WHOSE NOTE AND SECTION DIFFER IS ASKED - AND ITS WALLS STILL COUNT (2026-12-23; lib.plan_wall_legend).

A wall-type entry prints a NOTE (its layers, in words) and a SECTION (a drawing with callouts). When the two list
different layers, the entry's thickness is open: it is put in the contradictions list for the architect, BOTH
sources quoted - never one picked. Layered set B:

  - type 3: the note lists "1 LAYER OF 1 1/2" STUCCO", the section "1 LAYER OF 1/2" STUCCO" (12 1/2" against 11");
  - type 2A: the note lists 1-5/8" studs 24" O.C. and one layer of 5/8" panels; the section studs @ 16" O.C. and
    two layers each side.

Walls of that type still count by length under their tag: only the thickness is open. The bound on a wall's thickness
(thickest_in) takes the open type at its thickest reading, said so; a type with NO reading still bounds nothing.

The vocabulary grows by three closed tokens, each a fact of drafting: '' is an inch mark (3'' RIGID INSULATION); a
size N"XN" (36"X48" sheet) is never a thickness; CAVITY [SPRAY] [FOAM] INSULATION fills the stud's cavity.
"""
from __future__ import annotations

import os
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

from lib import plan_wall_legend as L          # noqa: E402

T3_NOTE = ["NOTE:", "PARTITION TO BE AS FOLLOWS:", "1 LAYER OF 1 1/2\" STUCCO", "MTL LATH", "TYVEK BUILDNG PAPER OR EQUAL",
           "R-15CI, 3'' RIGID INSULATION-EXTERIOR SIDE", "16 GA 6\" MTL STUD", "WITH SOUND ATTENUATION BLANKET INSULATION",
           "R-13 CAVITY SPRAY FOAM INSULATION", "2 LAYERS OF 1/2\" DENSE BOARD AND",
           "2 LAYERS OF 1/2\" G.W.B TYPE C - INTERIOR SIDE", "UL DES UL U424.", "STC RATING 51, RAL-TL-90-166."]
T3_SECTION = ["CAULK & REINFORCED TAPE", "1 LAYER OF 1/2\" STUCCO", "ON MTL LATH", "1 LAYERS 1/2'' DENSEGLASS",
              "R-15CI, 3\" RIGID FOAM", "INSULATION", "INTERIOR", "EXTERIOR", "R-13, 4\" CAVITY SPRAY", "FOAM INSULATION",
              "ROW OF METAL", "6\" STUD@ 16\" O.C.", "2 LAYERS 1/2\" G.W.B.", "TYPE C", "METAL RUNNER", "CAULKING"]
T2A_NOTE = ["- 5/8\" SHEETROCK FIRECODE CORE GYPSUM PANELS", "OR FIBEROCK PANELS", "- 1-5/8\" 25 GAUGE STEEL STUDS 24\" O.C.",
            "- FACE LAYER JOINTS FINISHED", "- OPTIONAL VENEER PLASTER", "- 24 GA 36\"X48\" MTL SHT",
            "2 HR. FIRE RATED DRYWALL ASSEMBLY-UL DES U419"]
T2A_SECTION = ["BOTTOM OF SLAB", "CAULK & REINFORCED TAPE", "METAL RUNNER", "EXTERIOR", "2 LAYERS 5/8\" GYP. BD.",
               "TYPE 'X' EACH SIDE", "ROW OF METAL STUD", "@ 16\" O.C.", "24GA 36\"X48\"", "STEEL SHEET",
               "18\" MAX ABOVE FLOOR"]


def entry(tag, text, drawing, sheet="A-300", title="2 HR. FIRE RATED EXTERIOR LOAD-BEARING WALL"):
    e = L.Entry(tag=tag, sheet=sheet, page=14, title=title, bbox=(0, 0, 10, 10), text=list(text), drawing=list(drawing))
    L._settle(e)
    return e


def contra(es, tag):
    return [c for c in L.index(es)["contradictions"] if c["tag"] == tag]


class TheNoteAndSectionDiffer(unittest.TestCase):

    def test_type_3_quotes_both_stuccos(self):
        e = entry("3", T3_NOTE, T3_SECTION)
        self.assertIsNone(e.thick_in)
        c = contra([e], "3")
        self.assertEqual([x["kind"] for x in c], ["note_vs_section"])
        self.assertIn("1 1/2\" STUCCO", c[0]["why"])
        self.assertIn("1/2\" STUCCO", c[0]["why"].replace("1 1/2\" STUCCO", ""))
        self.assertEqual(sorted(c[0]["readings_in"]), [11.0, 12.5])

    def test_type_2a_quotes_the_spacing_and_the_layers(self):
        e = entry("2A", T2A_NOTE, T2A_SECTION, title="2 HR. MASONRY EQUIVALENT INTERIOR PARTITION FOR PUBLIC STAIRWELL")
        c = contra([e], "2A")
        self.assertEqual([x["kind"] for x in c], ["note_vs_section"])
        self.assertIn("24\"", c[0]["why"])
        self.assertIn("16\"", c[0]["why"])
        self.assertIn("2 LAYERS", c[0]["why"])

    def test_an_open_type_bounds_at_its_thickest_reading(self):
        known = entry("1", ["1 LAYER OF 5/8\" G.W.B EACH SIDE OF 2 1/2\" METAL STUD @ 16\" O.C."], [])
        t3 = entry("3", T3_NOTE, T3_SECTION)
        got = L.thickest_in([known, t3])
        self.assertEqual(got[0], 12.5)
        self.assertIn("thickest reading", got[1])
        self.assertIn("3", got[1])

    def test_an_open_type_with_no_reading_bounds_nothing(self):
        known = entry("1", ["1 LAYER OF 5/8\" G.W.B EACH SIDE OF 2 1/2\" METAL STUD @ 16\" O.C."], [])
        blind = entry("9", ["SEE SPECIFICATIONS"], ["ROW OF METAL STUD"])
        self.assertIsNone(L.thickest_in([known, blind])[0])

    def test_agreeing_note_and_section_are_not_a_contradiction(self):
        e = entry("1", ["1 LAYER OF 5/8\" G.W.B EACH SIDE", "OF 2 1/2\" METAL STUD @ 16\" O.C."],
                  ["1 LAYER 5/8\" GYP.", "BD. EACH SIDE", "ROW OF", "METAL STUD @", "16\" O.C."])
        self.assertEqual(e.thick_in, 3.75)
        self.assertEqual(contra([e], "1"), [])

    def test_the_three_tokens(self):
        self.assertEqual(L.layer_sum(["3'' RIGID INSULATION", "6\" MTL STUD"])[0], 9.0)
        self.assertEqual(L.layer_sum(["24 GA 36\"X48\" MTL SHT", "1 LAYER OF 5/8\" GYP. BD.", "3 5/8\" METAL STUD"])[0], 4.25)
        self.assertEqual(L.layer_sum(["6\" METAL STUD", "R-13, 4\" CAVITY SPRAY FOAM INSULATION", "1 LAYER OF 5/8\" GWB"])[0], 6.625)
        self.assertIsNone(L.layer_sum(["6\" METAL STUD", "7\" CAVITY SPRAY FOAM INSULATION"])[0])   # thicker than its stud

    def test_random_note_and_section_pairs(self):
        # over random boards, layer counts, studs and spacings drawn into a note and a section: a contradiction
        # exactly when a value both print differs, and then both readings are given
        rng = random.Random(1223)
        bad = []
        for n in range(200):
            def one():
                return (rng.choice((1, 2)), rng.choice(("1/2", "5/8")), rng.choice(("2 1/2", "3 5/8", "6")),
                        rng.choice((12, 16, 24)))
            a = one()
            b = a if rng.random() < 0.4 else one()
            note = [f"{a[0]} LAYER{'S' if a[0] > 1 else ''} OF {a[1]}\" G.W.B EACH SIDE", f"OF {a[2]}\" METAL STUD @ {a[3]}\" O.C.",
                    "- OPTIONAL VENEER PLASTER"]                     # an alternative: the note alone never settles it
            sec = [f"{b[0]} LAYERS {b[1]}\" GYP. BD." if b[0] > 1 else f"1 LAYER {b[1]}\" GYP. BD.", "EACH SIDE",
                   f"ROW OF {b[2]}\" METAL STUD", f"@ {b[3]}\" O.C."]
            e = entry("7", note, sec)
            c = contra([e], "7")
            if bool(c) != (a != b):
                bad.append((n, a, b, [x["why"] for x in c]))
        self.assertEqual(bad[:5], [], f"{len(bad)} of 200")


if __name__ == "__main__":
    unittest.main()
