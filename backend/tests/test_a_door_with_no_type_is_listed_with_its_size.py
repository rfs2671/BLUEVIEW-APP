"""A DOOR NO TAG AND NO SCHEDULE NAMES is listed with the width it is drawn and with the full size printed at it.

Before: a sliding door, a door whose text could not be used and a swing that was not read had their place and their
reason in the list and no width; a door with 36 x 84 printed in its tag was said to have no width printed at it (the
outline of the tag was taken for a dimension's line); and where a size was read, its height was dropped."""
import os
import sys

import pytest

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")]

from door_sheet import MODES, Read, Sheet, schedule  # noqa: E402

FULL = ("3'-0\" x 7'-0\"", '36" x 84"', "36x84", "3-0x7-0")


def _row(got, what):
    return next(r for r in got.page.rows if r.what == what)


@pytest.mark.parametrize("mode", MODES)
def test_a_sliding_door_with_no_tag_says_how_wide_its_panels_are_drawn(tmp_path, mode):
    s = Sheet(mode)
    s.cell(300, 500).door(36, None, "D-1")
    s.cell(900, 500).sliding(30)
    got = Read(s.read(tmp_path), [schedule({"D-1": "3'-0\""})])
    said = [x for x in got.left if "sliding" in x]
    assert len(said) == 1 and ('drawn about 30" wide each leaf or panel (at the ' in said[0]
                               or 'drawn about 2 sliding panels of 30" wide (at the ' in said[0]), got.left
    assert got.order == {"D-1 door": 1}                                   # listed, and given to no type


def test_the_stored_reading_says_the_drawn_width_without_the_drawings_read_again():
    from lib import plan_drawn_widths as pdw
    h = {"class": "untagged", "subject": "width not read", "counted": False, "sizes": [[1, 30.2, 2], [2, 17.9, 1]],
         "detail": "3 doors have no tag and are not in this count: no width is printed at this door (3) (2 at the top left, "
                   "1 at the bottom of the sheet)"}
    assert pdw.told(h) == ("3 doors have no tag and are not in this count: no width is printed at this door (3); drawn about "
                           'two leaves of 18" (1), 30" wide (2)'
                           + " (2 at the top left, 1 at the bottom of the sheet)")
    # one that says it already, one that is counted, and one that may be a cabinet's door are left as they are
    for other in (dict(h, detail='1 door has no tag and is not in this count: no width is printed; drawn about 36" from the drawing '
                                 "(one answer settles it)"), dict(h, counted=True), dict(h, **{"class": "unread_door", "subject": "perhaps a door"}),
                  dict(h, sizes=[]), dict(h, **{"class": "elevator"})):
        assert pdw.told(other) == other["detail"]


def test_what_is_not_a_leafs_width_is_not_said_as_one():
    from lib import plan_drawn_widths as pdw
    # a drawing whose leaves are not known is so far ACROSS; of a pocket door only the part that stands out is drawn
    assert pdw.drawn([[0, 63.0, 1]], "two sliding panels are drawn here") == '63" across'
    assert pdw.drawn([[0, 36.0, 1]], "two panels are drawn end to end") == '36" wide each leaf or panel'
    said = pdw.drawn([[-1, 10.4, 2], [1, 36.0, 1]], "a door that slides into a pocket in the wall is drawn here")
    assert said == '36" wide' and pdw.drawn([[-1, 10.4, 2]], "slides into a pocket") == ""


@pytest.mark.parametrize("text", FULL)
def test_a_full_size_with_no_schedule_is_listed_width_by_height(tmp_path, text):
    s = Sheet("")
    for k in range(3):
        s.cell(300 + 400 * k, 500).door(36, text)
    got = Read(s.read(tmp_path))
    r = _row(got, 'Doors with no tag, by width 36" doors')
    assert r.qty == 3 and "36 x 84 in (3)" in str(r.caveat), r


def test_two_heights_at_doors_of_one_width_are_both_said(tmp_path):
    s = Sheet("")
    for k, h in enumerate((80, 84, 84)):
        s.cell(300 + 400 * k, 500).door(36, f'36" x {h}"')
    r = _row(Read(s.read(tmp_path)), 'Doors with no tag, by width 36" doors')
    assert r.qty == 3 and "36 x 80 in (1), 36 x 84 in (2)" in str(r.caveat), r


@pytest.mark.parametrize("text", ("36x84", "3-0x7-0", "3'-0\"x7'-0\""))
def test_a_full_size_inside_the_tag_is_no_dimension(tmp_path, text):
    s = Sheet("")
    for k in range(3):
        s.cell(300 + 400 * k, 500).door(36, None, text)
    got = Read(s.read(tmp_path))
    r = _row(got, 'Doors with no tag, by width 36" doors')
    assert r.qty == 3 and "36 x 84 in (3)" in str(r.caveat) and not any("no width is printed" in x for x in got.left), (r, got.left)


def test_a_mark_with_no_schedule_says_the_full_size_printed_at_its_doors(tmp_path):
    s = Sheet("")
    for k in range(3):
        s.cell(300 + 400 * k, 500).door(36, '36" x 84"', "D-1")
    r = _row(Read(s.read(tmp_path)), "Door type D-1")
    assert r.qty == 3 and "36 x 84 in (3)" in str(r.caveat), r


def test_a_size_that_is_not_the_drawn_doors_is_never_its_size(tmp_path):
    s = Sheet("")
    for k in range(3):
        s.cell(300 + 400 * k, 500).door(28, "36x84")
    got = Read(s.read(tmp_path))
    assert not got.order and not any("84 in" in str(r.caveat) for r in got.page.rows), got.page.rows
    assert any('drawn about 28" wide' in x for x in got.left), got.left


def test_a_length_alone_at_a_dimension_line_is_still_a_dimension():
    from lib import plan_door_sizes as pds

    class Page:
        drawings = [{"items": [("l", (80, 112), (180, 112)), ("l", (97, 115), (103, 109))]}]
    word = lambda t: [(t, 100, 100, 130, 108, "ltr")]
    assert pds.sheet_sizes(Page(), word("3-0"))[0] == []
    assert [(t["width"], t["height"]) for t in pds.sheet_sizes(Page(), word("36x84"))[0]] == [(36.0, 84.0)]
