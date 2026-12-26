"""What the sleeve sheet quotes under the size of the holes is a note about the holes of pipes, else it says that the set gives none."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lib import plan_sleeve_sizes as Z  # noqa: E402

NONE = "no note of the set that could be read says how large a floor's hole is"


@pytest.mark.parametrize("text", [
    "4. OPENINGS LARGER THAN 4'-0\" SHALL BE DESIGNED AND DETAILED SEPARATELY.",
    "PRE DRILLED HOLES FOR SET BOLTS SHOULD NOT BE OVERSIZED MORE THAN 1/16\" FOR BOLT SIZES UP TO 1/2\".",
    "HOLES FOR EXPANSION ANCHORS SHALL NOT BE LARGER THAN THE ANCHOR.",
    "JOINTS SHALL CONSIST OF A RUBBER SEALING SLEEVE AND A STEEL SHIELD, 4 BANDS FOR PIPING 4\", 6 BANDS FOR PIPING 5\" AND LARGER.",
])
def test_a_note_about_another_hole_is_not_quoted(text):
    rule = Z.rule_for(Z.rules_in(text, "S-1"))
    assert rule["source"] == "none" and rule["why"] == NONE and rule["notes"] == []


@pytest.mark.parametrize("text", [
    "SLEEVES LARGER THAN 12\" SHALL BE REVIEWED BY THE ENGINEER.",
    "CORED HOLES GREATER THAN 6\" THROUGH THE SLAB SHALL NOT BE MADE WITHOUT APPROVAL.",
    "OPENINGS FOR PIPING LARGER THAN 8\" SHALL NOT BE CUT IN THE FIELD.",
])
def test_a_note_about_a_pipes_hole_is_still_shown(text):
    found = Z.rules_in(text, "S-1")
    assert found and Z.rule_for(found)["notes"] and "S-1" in Z.rule_for(found)["why"]


def test_a_rule_is_the_rule_beside_any_other_note():
    rule = "PROVIDE SLEEVES WITH AN INSIDE DIAMETER AT LEAST 1 INCH GREATER THAN THE OUTSIDE OF THE PIPE. "
    for more in ("", "OPENINGS LARGER THAN 3'-0\" SHALL BE DESIGNED SEPARATELY."):
        got = Z.rule_for(Z.rules_in(rule + more, "P-1"))
        assert got["source"] == "project_note" and got["add_in"] == 1.0
