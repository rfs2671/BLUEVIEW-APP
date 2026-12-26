"""Every drawn door is counted once, or named once with its sheet, its place and a true reason: on a PDF with no
layers, on one with a door layer only, and on one with door tag layers. Each test reads the "What to order" page, not a
step on the way to it. Synthetic drawings only.
Run alone: python -m pytest tests/test_every_drawn_door_is_counted_once_or_named.py"""
import math
import sys
from pathlib import Path

import pytest

pytest.importorskip("fitz")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from door_sheet import MODES, PPI, Read, Sheet, schedule  # noqa: E402

D1 = {"D1": "3'-0\"", "D2": "2'-6\""}


def _others(s, n=3, y=1300):
    """Ordinary doors with a printed width, so that the sheet is one the reader knows its way in."""
    for k in range(n):
        s.cell(300 + 300 * k, y).door(28, text='28"')
    return n


def _read(s, tmp_path, *schedules):
    return Read(s.read(tmp_path), schedules)


# ── 1. two single doors in one wall are never a pair ──────────────────────

@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("hands", [(1, 1), (-1, -1), (1, -1), (-1, 1)])
@pytest.mark.parametrize("post", [4, 36])
def test_two_doors_in_one_wall_are_two_doors(mode, hands, post, tmp_path):
    s = Sheet(mode)
    s.cell(500, 500)
    s.wall(-30, 0)
    s.wall(36, 36 + post)
    s.wall(72 + post, 102 + post)
    s.door(36, '36"', hand=hands[0], walls=False)
    s.door(36, '36"', hand=hands[1], x=36 + post, walls=False)
    _others(s)
    got = _read(s, tmp_path)
    assert got.order == {'Doors with no tag, by width 36" doors': 2, 'Doors with no tag, by width 28" doors': 3}, got.left


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("deg", [90, 45])
def test_two_doors_on_one_post_with_no_swing_drawn_are_two_doors(mode, deg, tmp_path):
    s = Sheet(mode)
    s.cell(500, 500)
    s.wall(-30, 0)
    s.wall(30, 34)
    s.wall(64, 94)
    s.door(30, '30"', hand=-1, walls=False, swing=False, deg=deg)
    s.door(30, '30"', hand=1, x=34, walls=False, swing=False, deg=deg)
    n = _others(s)
    got = _read(s, tmp_path)
    assert (got.confirmed, got.named) == (n + 2, 0), (got.order, got.left)


@pytest.mark.parametrize("mode", MODES)
def test_two_doors_either_side_of_a_partition_are_two_doors(mode, tmp_path):
    s = Sheet(mode)
    s.cell(500, 500)
    s.wall(-30, 0)
    s.wall(36, 41)
    s.wall(36, 41, 0, 90)                                   # the partition runs off the wall between the two rooms
    s.wall(77, 107)
    s.door(36, '36"', hand=1, walls=False)
    s.door(36, '36"', hand=-1, x=41, walls=False)
    _others(s)
    assert _read(s, tmp_path).order['Doors with no tag, by width 36" doors'] == 2


# ── 2. a mark never reaches through a wall for a door that prints its own width ──

@pytest.mark.parametrize("mode", MODES)
def test_a_mark_leaves_the_door_behind_the_wall_to_its_printed_width(mode, tmp_path):
    s = Sheet(mode)
    s.cell(500, 500).door(36, '36"')
    s.wall(-30, 90, 38, 43)                                 # the next room begins here
    s.oval(20, 58, "D1")                                    # its mark, with no door drawn at it
    s.cell(1100, 500).door(36, tag="D1")
    _others(s)
    got = _read(s, tmp_path, schedule(D1))
    assert got.order['Doors with no tag, by width 36" doors'] == 1, (got.order, got.left)


# ── 3. sliding doors ──────────────────────────────────────────────────────

def test_two_panels_that_overlap_are_one_sliding_door(tmp_path):
    s = Sheet("ncs")
    s.cell(500, 500).sliding(36, tags=('36"', '36"'))
    s.cell(1100, 500).door(36, tag='36"')
    closet = schedule({"1": "3'-0\"", "7": ""}, **{"7": "BEDROOM CLOSET DOUBLE DOOR"})
    got = _read(s, tmp_path, closet)
    assert got.order == {'Sliding door, two 36" panels': 1, 'Door tags by width 36" doors': 1}, got.left
    assert not any("7" in str(i.get("mark")) for i in got.items)


# ── 4. a tag that is a width is never also a mark nothing lists ───────────

def test_a_width_tag_is_one_line(tmp_path):
    s = Sheet("ncs")
    s.cell(500, 500).door(36, tag='36"')
    s.cell(1100, 500).door(36, tag="D1")
    got = _read(s, tmp_path, schedule(D1))
    assert got.order == {"D1 door": 1, 'Door tags by width 36" doors': 1}, got.left
    assert not any("not in the" in line and '36"' in line for line in got.left)


# ── 5. no silent door ─────────────────────────────────────────────────────

def _silent(s, kind):
    if kind == "line and swing":
        s.line_door(32)
    elif kind == "pair of lines":
        s.walls(60)
        for x, a in ((0, 0), (60, 180)):
            s.line((x, 0), (x, 30))
            s.arc((x, 0), 30, a, 90)
    elif kind == "gate":                                    # hung on a post, in no wall
        s.line((0, 0), (0, 36), "other")
        s.arc((0, 0), 36, 0, 90, "other")
    else:                                                   # drawn on a layer no door is looked for on
        s.walls(32)
        s.leaf((0, 0), 90, 32, -1, "other")
        s.arc((0, 0), 32, 0, 90, "other")


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("kind", ["line and swing", "pair of lines", "gate", "another layer"])
def test_a_swing_no_leaf_explains_is_a_door_named(mode, kind, tmp_path):
    s = Sheet(mode)
    if mode:
        s.layers["other"] = s.doc.add_ocg("A-MISC")
    for k in range(2):
        _silent(s.cell(500 + 600 * k, 500), kind)
    n = _others(s)
    got = _read(s, tmp_path)
    assert got.confirmed + got.named == n + 2 and got.confirmed >= n, (got.order, got.left)
    if got.named:
        words = "at no wall opening" if kind == "gate" else "no tag and"
        (line,) = [x for x in got.left if words in x]           # one line for the sheet, with where to look
        assert "sheet A-101.00" in line and "of the sheet" in line, line


def _gate_stretched_to_size(s, layer):
    """A gate open 45 degrees, its curve a stock one stretched to fit: its centre is not the hinge."""
    a = math.radians(45)
    s.leaf((0, 0), 45, 34, -1, layer)
    tip, shut = (34 * math.cos(a), 34 * math.sin(a)), (34.0, 0.0)
    mid = ((tip[0] + shut[0]) / 2 + 2.4, (tip[1] + shut[1]) / 2 + 1.0)      # flatter than the circle about the hinge
    s.page.draw_bezier(s.at(*tip), s.at(mid[0] - 0.2, mid[1] + 3), s.at(mid[0] + 0.5, mid[1] - 3), s.at(*shut),
                       color=(0, 0, 0), width=0.3, oc=s.layers.get(layer, 0))


@pytest.mark.parametrize("mode", ["doors", "ncs"])
def test_a_gate_whose_curve_has_another_centre_is_named(mode, tmp_path):
    s = Sheet(mode)
    s.layers["other"] = s.doc.add_ocg("RAILING")
    _gate_stretched_to_size(s.cell(500, 500), "other")
    n = _others(s)
    got = _read(s, tmp_path)
    assert (got.confirmed, got.named) == (n, 1), (got.order, got.left)


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("tag", [None, "D1"])
def test_a_door_drawn_in_dashes_is_named_or_counted_by_its_tag(mode, tag, tmp_path):
    s = Sheet(mode)
    s.layers["other"] = s.doc.add_ocg("DASHED") if mode else 0
    s.cell(500, 500)
    s.walls(36)
    for x in (0, 1.5):
        for y in range(1, 36, 7):
            s.line((x, y), (x, min(y + 5, 36)), "other")
    for a in range(0, 90, 15):
        s.arc((0, 0), 36, a, a + 9, "other")
    s.says(18, 22, None, tag)
    n = _others(s)
    got = _read(s, tmp_path, *([schedule(D1)] if tag else []))
    if tag:
        assert got.confirmed == n + 1, (got.order, got.left)
        (line,) = [x for x in got.check if x.startswith("D1 (1)")]          # counted by its tag, and worth a look
        assert "could not be read; it is counted by its tag" in line and not any(x.startswith("D1") for x in got.left)
    else:
        assert (got.confirmed, got.named) == (n, 1), (got.order, got.left)


def test_two_swings_that_meet_are_no_third_door(tmp_path):
    """The dashes of two doors' swings, end to end, are followed as one more arc: it is no door and takes no tag."""
    from lib import plan_door_leaves as dl
    s = Sheet("doors")
    s.cell(500, 500)                                        # an entrance and the bath door beside it, both open 45
    for hinge, end in (((0, 0), 0), ((-5.5, 5.5), 90)):
        s.leaf(hinge, 45, 36, 1 if end else -1)
        s.arc(hinge, 36, 45, end)
    page = s.read(tmp_path)
    found = dl.openings(page, [], PPI)
    assert len(found) == 2
    pts = [tuple(s.at(36 * math.cos(math.radians(a)), 36 * math.sin(math.radians(a)))) for a in (2, 20, 40)] \
        + [tuple(s.at(-5.5 + 36 * math.cos(math.radians(a)), 5.5 + 36 * math.sin(math.radians(a)))) for a in (50, 70, 88)]
    x, y, r, _off = dl._circle(pts)
    one = {"hinge": (x, y), "r": r, "ends": (pts[0], pts[-1]), "sweep": 86.0, "leaf": pts[0], "layer": "DOORS",
           "pts": pts}
    page._door_swings = (page.drawings, PPI, [one])
    assert dl.unread_doors(page, found, PPI) == []
    assert len(dl.unread_doors(page, [], PPI)) == 1         # with no door read there, the same arc is one


def _chords(s, r, a, b, step=5.0):
    """An arc in the short lines a CAD print makes of it, on the other layer."""
    n = max(math.ceil((b - a) / step), 1)
    s.poly([(r * math.cos(math.radians(a + (b - a) * k / n)), r * math.sin(math.radians(a + (b - a) * k / n)))
            for k in range(n + 1)], "other", closed=False)


@pytest.mark.parametrize("mode", MODES)
def test_a_gate_whose_swing_is_dashes_and_dots_is_named(mode, tmp_path):
    s = Sheet(mode)
    s.layers["other"] = s.doc.add_ocg("SITE") if mode else 0
    s.cell(500, 500)
    s.walls(36)
    s.leaf((0, 0), 90, 36, layer="other")
    for a in range(0, 90, 10):                              # one long dash and two dots, unlike gaps between them
        for at, long in ((0, 3.0), (5, 0.8), (7.2, 0.8)):
            _chords(s, 36, a + at, a + at + long)
    n = _others(s)
    got = _read(s, tmp_path)
    assert (got.confirmed, got.named) == (n, 1), (got.order, got.left)


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("runs", [[(0, 25), (34, 36), (44, 46), (53, 55), (63, 65)],         # one long, then specks
                                  [(0, 3), (11, 13), (15, 18), (30, 32), (44, 47), (52, 54), (69, 72)]])
def test_the_chips_a_concrete_wall_is_filled_with_are_no_swing(mode, runs, tmp_path):
    s = Sheet(mode)
    s.layers["other"] = s.doc.add_ocg("CONC") if mode else 0
    s.cell(500, 500)
    s.wall(-30, 0)
    s.wall(24, 54)
    for a, b in runs:
        _chords(s, 24, a, b)
    n = _others(s)
    got = _read(s, tmp_path)
    assert (got.confirmed, got.named) == (n, 0), (got.order, got.left)


def test_a_mark_across_a_wall_line_from_the_nearest_door_says_so():
    from lib import plan_plan_tags as ppt
    from lib.plan_takeoff_plain import short_reason
    tags = [{"text": "D1", "x": 10.0, "y": 10.0, "behind_wall": True}, {"text": "D1", "x": 90.0, "y": 10.0}]
    here, across = ppt.tags_with_no_door(tags)
    assert "no door could be read at this mark. " in here["detail"]
    assert "on the mark's side of a wall line; the nearest door is across it" in across["detail"]
    unsure = ppt.tags_with_no_door(tags[1:], sure=False)[0]     # the sheet's doors are not read
    assert "no door could be read at this mark" in unsure["detail"]
    for item in (here, across, unsure):                         # the page prints each of them whole
        assert short_reason("Doors", item["detail"]) == item["detail"]


def _no_door(s, kind):
    """Arcs of a door's radius that are no door."""
    if kind == "basin":                                     # a bowl against a wall, its rim a third of a circle
        s.wall(-40, 40)
        s.line((-11, 1), (11, 1), "other")
        s.arc((0, 1), 21, 60, 120, "other")
        s.line((-10.5, 19), (-11, 1), "other")
        s.line((10.5, 19), (11, 1), "other")
    elif kind == "car":
        for r in (52, 60):
            s.arc((0, 0), r, -28, 28, "other")
    elif kind == "stair turning":                           # a way out round a newel, one of the treads its radius
        for k in range(7):
            s.line((11 * k, 0), (11 * k, 36), "other")
        for a in range(90, 181, 15):
            s.arc((0, 0), 36, a, a + 9, "other")
    else:
        s.arc((0, 0), 32, 100, 200, "other")


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("kind", ["basin", "car", "stair turning", "bare arc"])
def test_an_arc_with_no_leaf_is_no_door(mode, kind, tmp_path):
    s = Sheet(mode)
    if mode:
        s.layers["other"] = s.doc.add_ocg("SYMBOL")
    _no_door(s.cell(500, 500), kind)
    n = _others(s)
    got = _read(s, tmp_path)
    assert (got.confirmed, got.named) == (n, 0), (got.order, got.left)


@pytest.mark.parametrize("mode", MODES)
def test_doors_no_tag_names_are_said_with_their_number_and_place(mode, tmp_path):
    s = Sheet(mode)
    for k in range(4):
        s.cell(300 + 400 * k, 500).door(36, tag="D1")
    for k in range(2):
        s.cell(300 + 400 * k, 900).door(36)
    got = _read(s, tmp_path, schedule(D1))
    assert got.confirmed + got.at_least == 4 and got.named == 2, (got.order, got.left)
    assert not any("could not be read" in x for x in got.left), got.left


def test_a_second_door_in_a_tagged_symbol_is_named(tmp_path):
    s = Sheet("ncs")
    s.cell(500, 500)
    s.wall(-30, 0)
    s.wall(72, 102)
    s.door(36, tag="D1", walls=False)
    s.line((36, 0), (36, 36))                               # touching it, a door drawn as one line
    s.arc((36, 0), 36, 0, 90)
    s.cell(1100, 500).door(36, tag="D1")
    got = _read(s, tmp_path, schedule(D1))
    # (the two marks stand, and the door beside them is not explained: a minimum)
    assert got.at_least_widths == {"D1 door": 2} and not got.order and got.named == 1, (got.order, got.left)


def test_sliding_panels_off_the_door_layer_are_asked(tmp_path):
    s = Sheet("doors")
    s.layers["other"] = s.doc.add_ocg("A-MISC")
    s.cell(500, 500).sliding(36, 1.0, text='36"', layer="other")
    n = _others(s)
    got = _read(s, tmp_path)
    assert (got.confirmed, got.named) == (n, 1), (got.order, got.left)


def test_sliding_panels_in_a_thin_frame_on_the_window_layer_are_asked(tmp_path):
    s = Sheet("doors")
    s.layers["other"] = s.doc.add_ocg("WINDOW")
    s.cell(500, 500)
    for x0, x1 in ((-3, -1), (84, 86)):                     # a storefront's posts, and no wall end at the panels
        s.poly([(x0, -4), (x1, -4), (x1, 0), (x0, 0)], "other", 0.36)
    s.leaf((0, -4), 0, 42, 1, "other")
    s.leaf((21, -2), 0, 42, 1, "other")
    s.poly([(63, -4), (65, -4), (65, 0), (63, 0)], "other", 0.36)
    s.text(30, 14, '42"')
    n = _others(s)
    got = _read(s, tmp_path)
    assert (got.confirmed, got.named) == (n, 1), (got.order, got.left)


def test_an_untagged_door_on_a_door_layer_says_its_drawn_width(tmp_path):
    s = Sheet("ncs")
    for k in range(3):
        s.cell(300 + 400 * k, 500).door(36, tag="D1")
    s.cell(300, 900).door(30)
    got = _read(s, tmp_path, schedule(D1))
    (line,) = [x for x in got.left if x.startswith("1 door has no tag")]
    assert 'drawn about 30" wide' in line, line


@pytest.mark.parametrize("mode", MODES)
def test_the_sheet_note_says_what_is_not_looked_for(mode, tmp_path):
    s = Sheet(mode)
    s.cell(500, 500).walls(108)                             # a garage opening
    _others(s)
    got = _read(s, tmp_path, schedule(D1))
    said = [x for x in got.left if x.startswith("An opening with no tag")]
    assert said == ["An opening with no tag, no door leaf and no swing drawn (a garage door, a pocket door, a cased "
                    "opening) is not counted or named"]
    assert not any("An opening with no tag is not seen" in str(h) for h in got.health)


# ── 6. true words ─────────────────────────────────────────────────────────

@pytest.mark.parametrize("mode", MODES)
def test_a_mark_with_an_unread_door_and_a_mark_with_none(mode, tmp_path):
    s = Sheet(mode)
    s.cell(300, 500).door(36, tag="D1")
    s.cell(800, 500).line_door(36, tag="D1")
    s.cell(1300, 500).oval(0, 0, "D1")
    got = _read(s, tmp_path, schedule(D1))
    (read,), (none,) = ([x for x in lines if x.startswith("D1 (")] for lines in (got.check, got.left))
    assert read.startswith("D1 (1): the door drawn at this mark could not be read; it is counted by its tag")
    assert none.startswith("D1 (1): no door could be read at this mark. Check the plan at the mark")


def test_a_width_tag_off_its_drawn_leaf_names_both(tmp_path):
    s = Sheet("ncs")
    s.cell(500, 500).door(30, tag='36"')
    s.cell(1100, 500).door(36, tag='36"')
    got = _read(s, tmp_path)
    assert got.order == {'Door tags by width 36" doors': 2}
    (said,) = [x for x in got.check if x.startswith('36" (')]
    assert '36" and the door is drawn 30" wide' in said and "counted once" in said


@pytest.mark.parametrize("words", ['36" MIN', '36" CLEAR', '36" SPACE'])
def test_a_clearance_is_no_door_width(words, tmp_path):
    s = Sheet("")
    s.cell(500, 500).door(36)
    s.text(18, 21, words)
    n = _others(s)
    got = _read(s, tmp_path)
    assert (got.confirmed, got.named) == (n, 1), (got.order, got.left)


def test_a_closet_label_does_not_reach_through_a_wall(tmp_path):
    s = Sheet("ncs")
    s.cell(500, 500).door(36, tag='36"')
    s.wall(-30, 90, 38, 43)
    s.text(18, 47, "HWH")                                # the closet of the next room
    closet = schedule({"1": "3'-0\"", "7": ""}, **{"7": "HWH CLOSET DOUBLE DOOR"})
    got = _read(s, tmp_path, closet)
    assert not any("disagree" in str(i.get("detail")) for i in got.items if i["class"] == "width"), got.items


def test_a_row_of_a_table_is_no_door_tag(tmp_path):
    s = Sheet("ncs")
    for k in range(3):
        s.cell(400 + 400 * k, 500).door(36, tag="D1")
    s.cell(500, 900).door(36)
    s.text(18, 24, "D1")                                    # printed text on a plan whose tags have a layer
    got = _read(s, tmp_path, schedule(D1))
    # (the row keeps its three tags, and the door is named by the text at it: one line each, no total in the list)
    assert got.at_least_widths == {"D1 door": 3} and not got.order, (got.order, got.at_least_widths, got.left)
    assert sum(x.startswith("D1 (1): the door at this tag is drawn, and the tag could not be read") for x in got.left) == 1, got.left


# ── 7. only a drawn door is in the number, and one opening is one ─────────

def test_a_width_tag_with_no_door_is_not_in_the_number(tmp_path):
    s = Sheet("ncs")
    s.cell(500, 500).door(36, tag='36"')
    s.cell(1100, 500).oval(0, 0, '36"')
    got = _read(s, tmp_path)
    assert got.order == {'Door tags by width 36" doors': 1}
    assert any(x.startswith('36" (1): no door could be read at this width, so it is not in the count') for x in got.left), got.left


def test_the_far_tag_on_a_leader_is_its_doors(tmp_path):
    s = Sheet("ncs")
    s.cell(500, 500).door(36)
    s.line((14, 34), (60, 110), "iden", 0.35)
    s.oval(60, 115, '36"')
    s.cell(1100, 500).door(36, tag='36"')
    got = _read(s, tmp_path)
    assert (got.confirmed, got.named) == (2, 0), (got.order, got.left)
    assert not any("no door is drawn" in x for x in got.left)


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("kind", ["threshold", "folding", "uneven", "egress"])
def test_one_opening_is_one_door(mode, kind, tmp_path):
    s = Sheet(mode)
    s.cell(500, 500)
    if kind == "threshold":
        s.door(36, '36"')
        s.leaf((0, -4), 0, 36, 1)                           # the strip in the doorway
    elif kind == "folding":
        s.folding(48)
    elif kind == "uneven":
        s.pair(36, other=18)
    else:
        s.pair(32, egress=True)
    n = _others(s)
    got = _read(s, tmp_path)
    want = (n + 1, 0) if kind == "threshold" else (n, 1)
    assert (got.confirmed, got.named) == want, (got.order, got.left)


@pytest.mark.parametrize("printed", [True, False])
def test_a_layered_floor_with_no_tag_stores_each_door_once(printed, tmp_path):
    """The floor of a set whose marks are on other sheets: its doors are in one list, never in the rows and the count."""
    s = Sheet("ncs")
    for k in range(5):
        s.cell(300 + 380 * k, 500).door(36, '36"' if printed else None)
    got = _read(s, tmp_path, schedule(D1))
    rows = [r for r in got.rows if r.get("record_type") == "glyph"]
    assert len(rows) == (0 if printed else 5)
    assert (got.confirmed, got.named) == ((5, 0) if printed else (0, 5)), (got.order, got.left)
