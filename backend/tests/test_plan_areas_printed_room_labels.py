"""Room areas a plan prints as "126SF" labels and in its Light & Air table.

Measured on Baily (852 E 176th) AR.pdf p14-19, 2026-12-16: a floor plan prints
"BEDROOM #1" over "126SF" (the figure is ONE word, the name holds a "#1") and a
"LIGHT & AIR CALCULATIONS" table with an "APT 2B" heading and a row per room.
Neither is read by the one-line / "NNN SQ. FT." readers. The rules:

  - a printed room area is the architect's statement: a stated row, "not
    checked" (status refused, nothing computed), never agrees/checked;
  - label and table agreeing is "stated twice, agree" - still not measured;
  - label and table disagreeing refuses that room by name with both figures;
  - a label is NEVER given an apartment (no room map on a layerless set): the
    table's heading names the apartment, the label is counted against it.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lib import plan_areas  # noqa: E402

H = 9.5


def _words(text, x, y, h=H):
    out, x0 = [], x
    for t in text.split():
        w = 4.6 * len(t)
        out.append((t, x0, y, x0 + w, y + h, "ltr"))
        x0 += w + 3
    return out


def _label(name, fig, x, y):
    """A plan label: the name over the figure, both centred on x."""
    nw = sum(4.6 * len(t) + 3 for t in name.split()) - 3
    fw = 4.6 * len(fig)
    return _words(name, x - nw / 2, y) + [(fig, x - fw / 2, y + H + 1, x + fw / 2, y + 2 * H + 1, "ltr")]


def _table(rows, x=1500, y=0):
    """A Light & Air table: header, then (heading or (name, figure)) per line."""
    out = (_words("LIGHT & AIR CALCULATIONS", x + 20, y)
           + _words("Room Area Required 10% Provided >10% Required 5% Provided >5%", x + 37, y + 14))
    yy = y + 28
    for r in rows:
        if isinstance(r, str):
            out += _words(r, x, yy)
        else:
            name, fig = r
            out += _words(f"{name} {fig} SF 12.57 SF 25.00 SF 6.28 SF 12.52 SF", x, yy)
        yy += 13
    return out


class P:
    def __init__(self, boxes):
        self.directed_word_boxes = boxes


def _rows(boxes):
    return plan_areas.stated_only(P(boxes), "no room map")


def _by(rows):
    return {(r["unit"], r["name"], r["printed"]): r for r in rows}


def test_a_label_with_a_one_word_figure_is_a_stated_row_for_the_floor():
    got = _rows(_label("BEDROOM #1", "126SF", 300, 300) + _label("BATHROOM", "46SF", 600, 300))
    assert sorted((r["name"], r["printed"]) for r in got) == [("BATHROOM", 46.0), ("BEDROOM #1", 126.0)]
    for r in got:
        assert r["unit"] is None                       # no table: no apartment, never a guess
        assert r["status"] == "refused" and r["computed"] is None
        assert "stated once" in r["why"] and "Not checked" in r["why"]
        assert r["stated_by"] == ["plan label"]


def test_a_figure_inside_a_sentence_or_beside_a_tag_is_handled_as_before():
    sentence = _words("TRASH ROOM WALLS 1061SF", 100, 100)
    got = _rows(sentence)                               # no room: listed, never counted
    assert [(r["printed"], r["left_out"]) for r in got] == [(1061.0, "note")] and "line of text" in got[0]["why"]
    # a tag ("P2") and a dimension beside the label do not join its name
    tagged = _label("BATHROOM", "46SF", 300, 300) + _words("P2", 264, 311) + _words("S 36", 340, 300)
    got = _rows(tagged)
    assert [(r["name"], r["printed"]) for r in got] == [("BATHROOM", 46.0)]


def test_label_and_table_agreeing_is_stated_twice_with_the_tables_apartment_and_never_measured():
    boxes = (_label("BEDROOM #1", "126SF", 300, 300) + _label("LIVING ROOM", "171SF", 600, 300)
             + _table(["APT 2B", ("BEDROOM #1", "126"), ("LIVING ROOM", "171")]))
    got = _by(_rows(boxes))
    for key in (("2B", "BEDROOM #1", 126.0), ("2B", "LIVING ROOM", 171.0)):
        r = got[key]
        assert "stated twice, agree" in r["why"]
        assert r["status"] == "refused" and r["computed"] is None and r["diff_pct"] is None
        assert r["stated_by"] == ["Light & Air table", "plan label"]
    assert len(got) == 2                                # the labels are absorbed, not counted again


def test_label_and_table_disagreeing_refuses_the_room_by_name_with_both_figures():
    boxes = (_label("BEDROOM #1", "117SF", 300, 300)
             + _table(["APT 2B", ("BEDROOM #1", "126")]))
    got = _rows(boxes)
    assert len(got) == 2 and all(r["status"] == "refused" for r in got)
    for r in got:
        assert r["name"] == "BEDROOM #1"
        assert r["printed"] is None                     # neither figure is stated
        assert "REFUSED" in r["why"] and "117" in r["why"] and "126" in r["why"]
        assert "agree" not in r["why"].replace("Neither", "")
    assert {r["unit"] for r in got} == {None, "2B"}


def test_a_label_is_never_given_an_apartment_when_two_apartments_print_the_same_room():
    boxes = (_label("BEDROOM #1", "126SF", 300, 300)
             + _table(["APT 2B", ("BEDROOM #1", "126"), "APT 2C", ("BEDROOM #1", "126")]))
    got = _rows(boxes)
    assert sorted(r["unit"] for r in got) == ["2B", "2C"]
    for r in got:
        assert "stated once" in r["why"] and "stated twice" not in r["why"]
        assert r["stated_by"] == ["Light & Air table"] and r["printed"] == 126.0


def test_a_heading_naming_three_floors_gives_each_apartment_its_row():
    boxes = (_label("BEDROOM #1", "117SF", 300, 300)
             + _table(["APT 5A,6A,7A", ("BEDROOM #1", "117")]))
    got = _rows(boxes)
    assert sorted(r["unit"] for r in got) == ["5A", "6A", "7A"]
    assert all("stated twice" in r["why"] for r in got)


def test_a_table_room_with_no_label_is_stated_once_in_the_table():
    got = _rows(_table(["APT 4O", ("OFFICE", "125")]))
    assert [(r["unit"], r["name"], r["printed"]) for r in got] == [("4O", "OFFICE", 125.0)]
    assert "no plan label" in got[0]["why"] and got[0]["stated_by"] == ["Light & Air table"]


def test_a_label_whose_name_the_table_lacks_stays_a_floor_row_and_rows_carry_their_sources():
    boxes = (_label("CORRIDOR", "280SF", 300, 300)
             + _table(["APT 2B", ("BEDROOM #1", "126")]))
    rows = plan_areas.area_rows(_rows(boxes), {"sheet_number": "A-102.00", "sheet_title": "2ND FLOOR PLAN"})
    byname = {r["payload"]["name"]: r for r in rows}
    cor = byname["CORRIDOR"]
    assert cor["unit"] is None and cor["status"] == "refused"
    assert cor["payload"]["stated_by"] == ["plan label"] and cor["sheet_number"] == "A-102.00"
    bed = byname["BEDROOM #1"]
    assert bed["unit"] == "2B" and bed["payload"]["stated_by"] == ["Light & Air table"]
    assert bed["sheet_title"] == "2ND FLOOR PLAN"


def test_a_plan_with_no_such_labels_or_table_adds_nothing():
    # the existing readers are untouched: a one-line label and a "SQ. FT." label read as before
    boxes = _words("LIVING ROOM 236 SQ. FT.", 10, 100)
    got = _rows(boxes)
    assert [(r["name"], r["printed"], "stated_by" in r) for r in got] == [("LIVING ROOM", 236.0, False)]


def test_a_second_table_under_the_same_column_heads_is_not_the_light_and_air_table():
    """Legion prints "RECREATION WINDOW COMPLIANCE" under the same heads."""
    boxes = (_words("RECREATION WINDOW COMPLIANCE", 1520, 0)
             + _words("Room Area Required 10% Provided >10% Required 5% Provided >5%", 1537, 14)
             + _words("APT 2A", 1500, 28) + _words("BEDROOM #1 65 SF 6.52 SF", 1500, 41))
    assert _rows(boxes) == []


def test_a_name_that_is_no_room_is_never_a_room_area():
    """Legion: "OCCUPANCY LOAD FACTOR: 300SF x PERSON" is a figure in the label's shape."""
    got = _rows(_label("OCCUPANCY LOAD", "300SF", 300, 300))
    assert [(r["printed"], r["name"], r["left_out"]) for r in got] == [(300.0, "OCCUPANCY LOAD", "heading")]


def test_a_label_whose_name_line_runs_into_a_dimension_is_refused_by_name_not_cut_short():
    """Same rule as _name_above (#1088): never a shortened name. (A dimension printed OVER a whole room name is told apart:
    test_a_dimension_across_a_room_name_is_no_part_of_it.)"""
    boxes = _label("STAIRS", "53SF", 300, 300) + _words("17'-4\"", 252, 300)
    got = _rows(boxes)
    assert [(r["name"], r["printed"], r["status"]) for r in got] == [("(label not read whole)", 53.0, "refused")]
    assert "not read whole" in got[0]["why"]
    assert [r["name"] for r in _rows(_label("STAIRS", "53SF", 300, 300))] == ["STAIRS"]
