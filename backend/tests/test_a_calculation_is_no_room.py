"""A square-foot figure is a room's area only when it is printed as one.

An occupancy box prints "RECREATION ROOM:" over "300 SF /50 = 6.0 USE 6 PERSONS" and "APT #1:" over "700 SF /200 =
3.5": both were added to the rooms, one of them a second time and the other a whole apartment. Generated layouts, no
drawing: any room name, figure, size of print and place.
"""
import os
import random
import sys

import pytest

BACKEND = os.environ.get("AREAS_BACKEND") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)

from lib import plan_areas as A  # noqa: E402

ROOMS = ["BEDROOM", "BEDROOM #1", "LIVING ROOM", "KITCHEN", "RECREATION ROOM", "RETAIL SPACE", "BATH", "STUDIO APT",
         "APT 2B BEDROOM", "UNIT STORAGE", "CELLAR STAIR", "METER ROOM", "ROOF TERRACE", "BIKE STORAGE"]


def words(text, x, y, h=8.0, off=None):
    """One line of print as directed word boxes; `off` moves the baseline of single words."""
    out = []
    for i, w in enumerate(text.split()):
        wd = 0.55 * h * len(w)
        d = (off or {}).get(i, 0.0)
        out.append((w, x, y + d, x + wd, y + h + d, "ltr"))
        x += wd + 0.35 * h
    return out


def label(name, fig, x, y, h=8.0, **kw):
    return words(name, x, y, h, **kw) + words(fig, x, y + 1.25 * h, h)


class Page:
    def __init__(self, boxes):
        self.directed_word_boxes = boxes


def read(boxes):
    rows = A.stated_only(Page(boxes), "not measured")
    counted = [r for r in rows if not r.get("left_out") and r["name"] != "(label not read whole)"
               and "different areas" not in str(r["why"])]
    return counted, [r for r in rows if r.get("left_out")]


def pairs(rows):
    return sorted((r["name"], r["printed"]) for r in rows)


CALCS = ["/50 = 6.0 USE 6 PERSONS", "/ 200 = 3.5", "x 20% = 60", "X 9.5% = 101.08", "= 2.8 - OK", "+ 299.25 SF",
         "< 7,500 SF, OK", "> 101.08 SF", "\u00f7 15 = 20", "\u00d7 10%", ">= 80", "\u2264 500", "*2", "/(200)"]


@pytest.mark.parametrize("seed", range(40))
def test_a_figure_in_a_calculation_is_never_a_room(seed):
    r = random.Random(seed)
    h = r.uniform(4, 12)
    fig, name, calc = r.randint(20, 3000), r.choice(ROOMS), r.choice(CALCS)
    x, y = r.uniform(50, 900), r.uniform(50, 900)
    unit = r.choice(["SF", "SQ.FT.", "S.F.", "SQ. FT."])
    boxes = label(name + (r.choice(["", ":"]) if " " in name else ""), f"{fig} {unit} {calc}", x, y, h)
    counted, left = read(boxes)
    assert counted == []
    # the figure, and the second one of a calculation that prints two ("300 SF > 280 SF")
    assert left and fig in [r["printed"] for r in left] and len(left) <= 2
    assert all(r["left_out"] == "calculation" and "calculation" in r["why"] for r in left), [r["why"] for r in left]


@pytest.mark.parametrize("beside", [
    "/ TYP.", "/ KITCHEN", "- SEE DETAIL 4", "SEE NOTE 3", "/ 28.1 SM", "/ 28.1 SQ.M.", "= PER PLAN", "+/- 5", "<200'",
    "x HIGH CEILING", "+ CLOSET", "/ 2ND FLOOR", "THE ROOM HAS 2 DOORS"])
@pytest.mark.parametrize("name", ROOMS)
def test_a_room_beside_a_slash_or_a_sentence_still_counts(name, beside):
    counted, left = read(label(name, f"300 SF {beside}", 200, 200))
    assert pairs(counted) == [(name, 300.0)] and left == []


def test_the_areas_own_sum_is_still_the_rooms_area():
    counted, left = read(label("BEDROOM", "10' x 12' = 120 SF", 200, 200))
    # counted, or listed with its reason: never neither
    assert [r["printed"] for r in counted + left if r["printed"]] == [120.0]


@pytest.mark.parametrize("name", ["APT #1:", "APT 4A", "APT 4-B UPPER", "UNIT 3", "2 BEDROOM UNIT", "2ND FLOOR", "PENTHOUSE",
                                  "CELLAR", "TOTAL", "SECOND FLOOR", "APARTMENT 12 TOTAL"])
def test_a_whole_apartment_or_floor_is_not_added_to_its_rooms(name):
    boxes = label("BEDROOM #1", "120 SF", 100, 100) + label("LIVING ROOM", "210 SF", 300, 100) + label(name, "700 SF", 500, 400)
    counted, left = read(boxes)
    assert pairs(counted) == [("BEDROOM #1", 120.0), ("LIVING ROOM", 210.0)]
    assert [(r["printed"], r["left_out"]) for r in left] == [(700.0, "whole")]


@pytest.mark.parametrize("name", ROOMS)
def test_a_rooms_name_is_never_a_whole(name):
    assert not A.is_a_whole(name)


@pytest.mark.parametrize("seed", range(30))
def test_a_room_in_its_plan_and_in_a_box_is_counted_once(seed):
    r = random.Random(seed)
    name, fig = r.choice(["RECREATION ROOM", "LIVING ROOM", "STORAGE ROOM", "RETAIL SPACE"]), r.randint(50, 900)
    boxes = label(name, f"{fig} SF", 100, 100) + label(name + ":", f"{fig} SF", 900, 700)
    counted, left = read(boxes)
    assert pairs(counted) == [(name, float(fig))]
    assert [x["left_out"] for x in left] == ["twice"] and "counted once" in left[0]["why"]


def test_two_rooms_of_one_name_and_one_size_in_one_plan_are_two_rooms():
    counted, left = read(label("BEDROOM", "120 SF", 100, 100) + label("BEDROOM", "120 SF", 500, 100))
    assert pairs(counted) == [("BEDROOM", 120.0)] * 2 and left == []


def test_a_box_line_no_label_repeats_is_the_rooms_only_print_and_counts():
    counted, left = read(label("RECREATION ROOM:", "300 SF", 100, 100) + label("BEDROOM", "120 SF", 500, 100))
    assert pairs(counted) == [("BEDROOM", 120.0), ("RECREATION ROOM:", 300.0)] and left == []


def test_a_box_and_a_label_that_disagree_give_no_number():
    counted, left = read(label("RECREATION ROOM", "300 SF", 100, 100) + label("RECREATION ROOM:", "312 SF", 600, 500))
    assert counted == [] and sorted(r["printed"] for r in left) == [300.0, 312.0]


def _titled(title, x, y):
    return words(title, x, y, 12) + words("SCALE: 1/4\" = 1'-0\"", x, y + 16, 7)


def test_one_floor_drawn_twice_is_counted_once_and_two_floors_twice():
    from lib.plan_scale import find_scale_notes
    left_plan = label("TOILET", "38 SF", 200, 200) + label("LOBBY", "90 SF", 300, 200)
    right_plan = label("TOILET", "38 SF", 1200, 200)
    same = left_plan + right_plan + _titled("1ST FLOOR PLAN", 200, 600) + _titled("1ST FLOOR PARKING PLAN", 1200, 600)
    other = left_plan + right_plan + _titled("1ST FLOOR PLAN", 200, 600) + _titled("2ND FLOOR PLAN", 1200, 600)
    assert len(find_scale_notes(same)) == 2
    counted, left = read(same)
    assert pairs(counted) == [("LOBBY", 90.0), ("TOILET", 38.0)] and [r["left_out"] for r in left] == ["twice"]
    counted, left = read(other)
    assert pairs(counted) == [("LOBBY", 90.0), ("TOILET", 38.0), ("TOILET", 38.0)] and left == []


def test_two_parts_of_one_floor_are_both_counted():
    a = label("STORAGE", "38 SF", 200, 200) + label("LOBBY", "90 SF", 300, 200)
    b = label("STORAGE", "38 SF", 1200, 200)
    counted, left = read(a + b + _titled("1ST FLOOR PLAN EAST", 200, 600) + _titled("1ST FLOOR PLAN WEST", 1200, 600))
    assert len(counted) == 3 and left == []
    own = b + label("KITCHEN", "70 SF", 1300, 200) + label("LOUNGE", "71 SF", 1400, 200)
    counted, left = read(a + own + _titled("1ST FLOOR PLAN", 200, 600) + _titled("1ST FLOOR SHOPS", 1200, 600))
    assert len(counted) == 5 and left == []


@pytest.mark.parametrize("a,b,same", [("81.06 SF", "81 SF", True), ("81.6 SF", "81 SF", False), ("82.6 SF", "83 SF", True),
                                      ("154.29 SF", "154.3 SF", True), ("120 SF", "121 SF", False), ("120 SF", "120SF", True),
                                      ("1,204.5 SF", "1204.5 SF", True)])
def test_a_rounded_figure_is_the_same_figure(a, b, same):
    assert A.same_figure(a, b) is same and A.same_figure(b, a) is same


@pytest.mark.parametrize("seed", range(20))
def test_a_word_on_another_baseline_leaves_the_rooms_name(seed):
    r = random.Random(seed)
    h = r.uniform(6, 12)
    stray, name = r.choice(["CM SD", "SD", "TRAVEL DISTANCE"]), r.choice(["BEDROOM #2", "LIVING ROOM", "KITCHEN"])
    n = len(stray.split())
    d = r.choice([-1, 1]) * r.uniform(0.25, 0.4) * h
    counted, _left = read(label(f"{stray} {name}", "107 SF", 300, 300, h, off={i: d for i in range(n)}))
    assert [r_["printed"] for r_ in counted] == [107.0]
    assert counted[0]["name"] == name


def test_words_on_one_baseline_are_shown_as_printed():
    counted, _left = read(label("MASTER BEDROOM #2", "107 SF", 300, 300))
    assert pairs(counted) == [("MASTER BEDROOM #2", 107.0)]
    counted, _left = read(label("CM SD BEDROOM #2", "107 SF", 300, 300))
    assert pairs(counted) == [("CM SD BEDROOM #2", 107.0)]          # nothing shows whose words they are


def test_a_word_printed_twice_in_one_place_is_one_word():
    line = label("LIVING ROOM", "152 SF", 300, 300)
    counted, _left = read(line + [tuple(b) for b in line])
    assert pairs(counted) == [("LIVING ROOM", 152.0)]


def test_a_limit_is_no_room_and_a_space_called_area_is_one():
    counted, left = read(label("TRASH STORAGE", "3 SF MAX. / D.U.", 300, 300) + label("PASSIVE RECREATION AREA", "2000 SF", 700, 300)
                         + label("FLOOR AREA", "999 SF", 300, 700))
    assert pairs(counted) == [("PASSIVE RECREATION AREA", 2000.0)]
    assert sorted(r["left_out"] for r in left) == ["limit", "whole"]


def _light_air(rows, x=1500, y=0, h=8.0):
    """A Light & Air table: its title, its column heads, then an apartment's heading or a room's line."""
    out = words("LIGHT & AIR CALCULATIONS", x + 20, y, h) + words("Room Area Required 10% Provided >10% Required 5% Provided >5%", x + 37, y + 14, h)
    for i, r in enumerate(rows):
        out += words(r, x, y + 28 + 13 * i, h)
    return out


@pytest.mark.parametrize("label_fig,table_fig,rooms,total", [
    ("81.06 SF", "81 SF", 1, 81.06),            # the table rounds the plan's figure: one room, at the finer print
    ("81 SF", "81 SF", 1, 81.0),
    ("81.6 SF", "81 SF", 0, 0.0),               # not that figure: both are shown, neither is counted
])
def test_a_room_in_its_plan_and_in_the_light_table_is_one_room(label_fig, table_fig, rooms, total):
    table = _light_air(["APT 2B", f"BEDROOM #1 {table_fig} 12.57 SF 25.00 SF 6.28 SF 12.52 SF"])
    rows = A.stated_only(Page(label("BEDROOM #1", label_fig, 200, 200) + table), "not measured")
    said = [A.stated_text(r) for r in A.area_rows(rows, {"page_no": 1})]
    counted = [t for t in said if t["kind"] in ("plan", "table", "twice")]
    assert (len(counted), sum(t["figure"] for t in counted)) == (rooms, total)


def test_what_is_left_out_reaches_the_takeoff_with_its_reason_and_no_number():
    rows = A.stated_only(Page(label("BEDROOM", "120 SF", 100, 100) + label("APT #1:", "700 SF /200 = 3.5", 600, 500)), "not measured")
    said = [A.stated_text(r) for r in A.area_rows(rows, {"page_no": 1}) if r["payload"].get("left_out")]
    assert len(said) == 1 and said[0]["kind"] == "not_room" and "calculation" in said[0]["sentence"]
    from lib import plan_takeoff_plain as P
    t = {"rooms": 1, "sf": 120.0, "unread": 0, "disagree": 0, "not_room": 1}
    text = P.area_words(t)
    assert "1 of 1 printed areas" in text and "1 more printed figure is not a room of its own" in text
    assert "700 SF" in P.short_reason("Areas", said[0]["sentence"], "2")
