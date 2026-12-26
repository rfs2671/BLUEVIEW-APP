"""A LEGEND'S NOTE SETTLES WHAT ITS SECTION LEAVES OUT (2026-12-23; lib.plan_wall_legend._settle / layer_sum).

Layered set B's wall types 1 and 2 print a NOTE that lists every layer with its thickness - the stud too
("1 LAYER OF 5/8" G.W.B EACH SIDE OF 2 1/2" METAL STUD @ 16" O.C.") - beside a SECTION whose callouts name the stud
without its width ("ROW OF METAL STUD @ 16" O.C."). The section leaves the width out; the note prints it. That is
not a contradiction: the type's thickness is the note's layer sum, cited as such (type 1: 3.75", type 2: 6.125").

  - the note must print EXACTLY ONE stud width, and its every thickness must be of a known kind (a closed list);
  - a note that names its stud with no width either still refuses, as before;
  - insulation "WITH" a stud ("OF 3 5/8" METAL STUD ... WITH 3" SOUND ATTENUATION BLANKET INSULATION") is inside the
    stud's cavity: it adds nothing - when it is no thicker than the stud. Thicker, it is not known, and refuses.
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

SECTION = ["BOTTOM OF SLAB", "CAULK & REINFORCED TAPE", "METAL RUNNER", "1 LAYER 5/8\" GYP.", "BD. EACH SIDE",
           "ROW OF", "METAL STUD @", "16\" O.C.", "CAULKING", "METAL RUNNER", "FINISH T.B.D.", "TOP OF SLAB"]
SECTION2 = ["BOTTOM OF SLAB", "CAULK & REINFORCED TAPE", "METAL RUNNER", "2 LAYERS 5/8\" GYP. BD.", "TYPE 'X' EACH SIDE",
            "ROW OF METAL STUD", "@ 16\" O.C.", "METAL RUNNER", "CAULKING", "FINISH T.B.D.", "TOP OF SLAB"]


def settle(text, drawing, tag="1"):
    e = L.Entry(tag=tag, sheet="A-300", page=14, title="NON FIRE RATED INTERIOR NON-BEARING PARTITION",
                bbox=(0, 0, 10, 10), text=list(text), drawing=list(drawing))
    L._settle(e)
    return e


class TheNoteSettlesTheStud(unittest.TestCase):

    def test_type_1_is_the_notes_layer_sum(self):
        e = settle(["NOTE:", "PARTITION TO BE AS FOLLOWS:", "1 LAYER OF 5/8\" G.W.B EACH SIDE",
                    "OF 2 1/2\" METAL STUD @ 16\" O.C."], SECTION)
        self.assertEqual(e.thick_in, 3.75)
        self.assertIn("note", e.thick_from)
        self.assertIn("2 1/2\"", e.thick_from)
        self.assertEqual(e.no_width_stud, "")

    def test_type_2_with_cavity_insulation_is_the_notes_layer_sum(self):
        e = settle(["NOTE:", "PARTITION TO BE AS FOLLOWS:", "2 LAYERS OF 5/8\" G.W.B TYPE 'X' EACH SIDE",
                    "OF 3 5/8\" METAL STUD @ 16\" O.C.", "WITH 3\" SOUND ATTENUATION BLANKET INSULATION.",
                    "UL DES U412.", "STC RATING 55,  SA-800421"], SECTION2, tag="2")
        self.assertEqual(e.thick_in, 6.125)
        self.assertIn("3 5/8\"", e.thick_from)

    def test_insulation_thicker_than_its_stud_is_not_known(self):
        s, why, _nw, _w = L.layer_sum(["1 LAYER OF 5/8\" G.W.B EACH SIDE OF 2 1/2\" METAL STUD @ 16\" O.C.",
                                       "WITH 3 1/2\" SOUND ATTENUATION BLANKET INSULATION."])
        self.assertIsNone(s)
        self.assertIn("3 1/2\"", why)

    def test_a_note_with_no_stud_width_either_still_refuses(self):
        e = settle(["1 LAYER OF 5/8\" G.W.B EACH SIDE OF METAL STUD @ 16\" O.C."], SECTION)
        self.assertIsNone(e.thick_in)
        self.assertTrue(e.no_width_stud)

    def test_a_note_with_two_stud_widths_does_not_settle_a_section_without_one(self):
        e = settle(["1 LAYER OF 5/8\" G.W.B EACH SIDE OF 2 1/2\" METAL STUD @ 16\" O.C.",
                    "OR 3 5/8\" METAL STUD @ 16\" O.C. AT PLUMBING WALLS"], SECTION)
        self.assertIsNone(e.thick_in)

    def test_random_notes(self):
        # over random boards, layer counts and stud widths: the note's sum when the section has no width and the
        # note one; never a thickness when the note's stud has none
        rng = random.Random(1223)
        studs = [("1 5/8\"", 1.625), ("2 1/2\"", 2.5), ("3 5/8\"", 3.625), ("4\"", 4.0), ("6\"", 6.0)]
        boards = [("1/2\"", 0.5), ("5/8\"", 0.625)]
        bad = []
        for n in range(200):
            (sw, sv), (bw, bv) = rng.choice(studs), rng.choice(boards)
            k = rng.choice((1, 2))
            each = rng.random() < 0.7
            ins = rng.random() < 0.5
            txt = [f"{k} LAYER{'S' if k > 1 else ''} OF {bw} G.W.B{' EACH SIDE' if each else ''}",
                   f"OF {sw} METAL STUD @ 16\" O.C."]
            if ins:
                txt.append(f"WITH {sw} SOUND ATTENUATION BLANKET INSULATION.")
            want = round(k * bv * (2 if each else 1) + sv, 3)
            e = settle(txt, SECTION)
            if e.thick_in != want:
                bad.append((n, txt, e.thick_in, want, e.layer_why))
            e = settle([t.replace(f"OF {sw} METAL", "OF METAL") for t in txt], SECTION)
            if e.thick_in is not None:
                bad.append((n, "no width", e.thick_in))
        self.assertEqual(bad[:5], [], f"{len(bad)} of 400")


if __name__ == "__main__":
    unittest.main()
