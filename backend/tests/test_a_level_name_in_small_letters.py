"""A section that writes "2nd FLOOR" over "EL. 33.21'" gave no floor heights, and so no 3D model: the search before the reader asked
only for names in capitals, and the reader, which takes both, never saw them."""
from __future__ import annotations

import re
import sys
from fractions import Fraction
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lib import plan_floor_to_floor as F  # noqa: E402

FORMS = {"capitals": ("CELLAR FLOOR", "2ND FLOOR", "3RD FLOOR", "ROOF"), "ordinals": ("Cellar FLOOR", "2nd FLOOR", "3rd FLOOR", "ROOF"),
         "words": ("Cellar Floor", "Second Floor", "Third Floor", "Roof"), "small": ("cellar floor", "2nd floor", "3rd floor", "roof")}


def _page(names, elevations=(12.54, 23.21, 33.54, 43.87), printed=("10'-8\"", "10'-4\"", "10'-4\"")):
    rows = []
    for k, (n, e) in enumerate(zip(names, elevations)):
        y = 900 - 100 * k
        rows += [{"quote": n, "bbox": [100, y, 150, y + 9]}, {"quote": f"EL. {e:.2f}'", "bbox": [102, y + 10, 150, y + 19]}]
    rows += [{"quote": d, "bbox": [200, 850 - 100 * k, 210, 870 - 100 * k]} for k, d in enumerate(printed)]
    rows.append({"quote": "ALL WORK SHALL COMPLY WITH THE BUILDING CODE, AND EACH FLOOR IS TO BE FIRE STOPPED.", "bbox": [500, 500, 900, 510]})
    return [dict(r, ordinal=i, page_id="p", sheet_number="A-300") for i, r in enumerate(rows)]


def _fetched(rows):
    """what the server's search gives the reader of a page with "EL." marks (server._section_mark_rows)"""
    return [r for r in rows if any(re.search(q, r["quote"]) for q in (F.LEVEL_MARK_QUERY, F.LEVEL_FORM_QUERY, F.POSITIONAL_CONTEXT_QUERY))]


@pytest.mark.parametrize("form", FORMS)
def test_the_heights_are_read_however_the_name_is_written(form):
    rows = _page(FORMS[form])
    marks = F.page_marks(_fetched(rows))
    assert [m["token"] for m in marks] == ["CELLAR", "FLOOR_2", "FLOOR_3", "ROOF"]
    assert marks == F.page_marks(rows), "the search leaves out nothing that the reader reads"
    assert [i["inches"] for i in F.derive(marks)["intervals"]] == [Fraction(128), Fraction(124), Fraction(124)]


@pytest.mark.parametrize("form", FORMS)
def test_a_step_that_is_not_printed_is_still_refused(form):
    assert F.page_marks(_fetched(_page(FORMS[form], printed=("10'-8\"", "10'-4\"")[:1]))) == []


def test_a_sentence_is_not_fetched():
    assert [r["quote"] for r in _page(FORMS["ordinals"]) if r not in _fetched(_page(FORMS["ordinals"]))] == [
        "ALL WORK SHALL COMPLY WITH THE BUILDING CODE, AND EACH FLOOR IS TO BE FIRE STOPPED."]
