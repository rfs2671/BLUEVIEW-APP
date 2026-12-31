"""What the fifth review of the drawn doors found, each on a drawing made here: what the ledger (lib.plan_door_ledger) let
through as confirmed, then the readers under it. Synthetic drawings only.
Run alone: python -m pytest tests/test_what_the_fifth_review_of_drawn_doors_found.py"""
import math
import sys
from pathlib import Path

import pytest

fitz = pytest.importorskip("fitz")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from door_sheet import MODES, Read, Sheet, schedule  # noqa: E402
from test_what_the_fourth_review_of_drawn_doors_found import FEET, Several, _least, _marks, _place, _said, _sure  # noqa: E402

FT = {**FEET, 48: "4'-0\"", 60: "5'-0\"", 96: "8'-0\""}
NCS = {"door": "XR|A-Door", "glaz": "XR|A-Glaz", "wall": "XR|A-Wall"}


@pytest.fixture(autouse=True)
def _every_sheet_is_read(caplog):
    """A sheet whose reading breaks is told as "at least", and a test of these would pass on that."""
    yield
    assert not [r.getMessage() for r in caplog.get_records("call") if r.exc_info]


def _list(**widths):
    return schedule({m: FT[w] for m, w in widths.items()})


def _wide(w):
    return f'Doors with no tag, by width {w}" doors'


def _all(got):
    return [(r.what, r.qty, r.checked, r.minimum_why) for r in got.page.rows], got.left, got.check


def _d1(s, n, w=36, tag="D1"):
    return [lambda: s.door(w, None, tag)] * n


# ── 1. two floors on one sheet, and plans that stand for more floors than were read ──────────

def _town(path, joined=True, more=None):
    """Two plans on one sheet, each with its own title: 36, 36, 32, 32 on the first floor, 30, 30, 30, 32 on the second.
    `joined`: the rooms stand in one outer wall (else the doors stand alone, and no drawing is found over a title)."""
    s = Sheet("ncs")
    for left, title, widths in ((250, "FIRST FLOOR PLAN", (36, 36, 32, 32)), (1350, "SECOND FLOOR PLAN", (30, 30, 30, 32))):
        if joined:
            s.cell(left - 100, 180)
            s.outline([(0, 0), (540, 0), (540, 560), (0, 560)], "wall", 1.4)
            for y in (76.7, 343.3):
                s.wall(0, 540, y - 1, y + 1)
        for k, w in enumerate(widths):
            s.cell(left + 250 * (k % 3), 300 + 400 * (k // 3)).door(w, f'{w}"')
        s.page.insert_text((left, 1100), title, fontsize=14)
        s.page.insert_text((left, 1114), "SCALE: 1/4\" = 1'-0\"", fontsize=9)
    if more:
        more(s)
    s.doc.save(path)


def _passed(path, title):
    from lib import plan_glyph_pass as glyphs, plan_openings as popen, plan_search as ps
    from lib import plan_takeoff_export as export, plan_takeoff_plain as plain
    from lib.plan_page import PlanPage
    page = {"project_id": "p", "company_id": "c", "file_id": "f", "file_hash": "h", "file_name": "x.pdf", "page_id": "pg0",
            "page_number": 1, "sheet_number": "A-1", "sheet_title": title, "printed_sheet_title": title,
            "discipline": "architectural", "drawing_track": "filed"}
    out = glyphs.run_pass([page], lambda p: PlanPage(path, 1), [], [], track="filed", opening_schedules=[])
    rows = out["opening_rows"]
    for i, r in enumerate(rows):
        r["ordinal"] = i
    recs = list(rows) + list(out["rows"]) + [dict(x, record_type="set_health") for x in out["opening_health"]]
    assert popen.families([]) == {}
    c = ps.glyph_census("refusals", "p", ["pg0"], 0, track="filed", scope=ps.OPENING)
    c["count"] = sum(1 for r in rows if ps.glyph_in_census(r, c))
    return plain.plain(export.build(recs + [c]))


def test_two_floor_plans_on_one_sheet_are_each_counted_once(tmp_path):
    path = str(tmp_path / "town.pdf")
    _town(path)
    page = _passed(path, "FIRST AND SECOND FLOOR PLANS")
    assert {r.what: r.qty for r in page.rows if r.checked} == {_wide(36): 2, _wide(32): 3, _wide(30): 3}, page.rows
    assert {r.what: r.floors for r in page.rows}[_wide(32)] == (("1", 2), ("2", 1))


def test_two_titles_with_no_drawing_found_over_them_are_no_two_floors(tmp_path):
    """Each floor was then read as the whole sheet, and every door of it counted once for each."""
    path = str(tmp_path / "town.pdf")
    _town(path, joined=False)
    page = _passed(path, "FIRST AND SECOND FLOOR PLANS")
    assert not [r for r in page.rows if r.checked], [(r.what, r.qty) for r in page.rows]
    assert any("were not counted here: this sheet has a floor plan that was not read" in n.what for n in page.not_checked)


def test_a_door_off_both_plans_of_a_sheet_is_not_counted_on_each(tmp_path):
    path = str(tmp_path / "town.pdf")
    _town(path, more=lambda s: s.cell(1200, 1350).door(36, '36"'))
    page = _passed(path, "FIRST AND SECOND FLOOR PLANS")
    rows = {r.what: r for r in page.rows}
    assert rows[_wide(32)].checked and rows[_wide(32)].qty == 3 and rows[_wide(30)].qty == 3
    row = rows[_wide(36) + " (at least)"]
    assert row.qty == 2 and any("outside the plans of this sheet" in n.what for n in page.not_checked), (row, page.not_checked)


def _floor_of(s, n1, n2):
    return _place(s, _d1(s, n1) + _d1(s, n2, 32, "D2") + [lambda: s.door(28, '28"')] * 2)


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("title", ["2ND FLOOR PLAN (TYP. FOR 3-6)", "2ND FLOOR PLAN (3-6 SIM.)",
                                   "2ND FLOOR PLAN (FLOORS 3 THRU 6 SIMILAR)", "2ND FLOOR PLAN - TYPICAL"])
def test_a_title_that_speaks_of_more_floors_than_were_read_leaves_no_sure_number(title, mode, tmp_path):
    got = Several(tmp_path, [(_floor_of(Sheet(mode), 4, 3), "A-101.00", "1ST FLOOR PLAN", "floor", {}),
                             (_floor_of(Sheet(mode), 5, 3), "A-102.00", title, "floor", {})], [_marks(D1=36, D2=32)])
    assert not got.order, _all(got)
    assert _least(got, "D1 door") == 9 and "may be on other floors too" in " ".join(r.minimum_why for r in got.page.rows)


@pytest.mark.parametrize("title", ["2ND FLOOR PLAN", "2ND FLOOR PLAN - UNIT 3", "3RD FLOOR PLAN SCALE 1/4", "4TH-6TH FLOOR PLAN"])
def test_a_plain_floor_title_is_no_more_floors(title):
    from lib.plan_sheet_roles import more_floors
    assert not more_floors(title)


# ── 2. a part of the floor drawn again, whatever its title ──────────

def _again(mode, title, ppi=1.5):
    s = Sheet(mode)
    _place(s, _d1(s, 6) + _d1(s, 2, 30, "D3"))
    s.page.insert_text((300, 870), "2ND FLOOR PLAN", fontsize=14)
    s.page.insert_text((300, 884), "SCALE: 1/4\" = 1'-0\"", fontsize=9)
    s.page.draw_rect(fitz.Rect(300, 1080, 1400, 1500), color=(0, 0, 0), width=0.8)
    s.ppi = ppi
    for k in range(2):
        s.cell(450 + 500 * k, 1200).door(30, None, "D3")
    s.page.insert_text((300, 1530), title, fontsize=14)
    s.page.insert_text((300, 1544), f"SCALE: 1/{'4' if ppi == 1.5 else '2'}\" = 1'-0\"", fontsize=9)
    s.ppi = 1.5
    return s


@pytest.mark.parametrize("mode", ["", "ncs"])
@pytest.mark.parametrize("title", ["UNIT A PLAN", "TYPICAL BATHROOM PLAN", "TOILET ROOM PLAN", "KEY PLAN", "DETAIL PLAN AT ENTRY",
                                   "BLOW-UP PLAN", "ACCESSIBLE BATHROOM LAYOUT"])
def test_a_part_drawn_again_is_never_counted_twice_as_sure(title, mode, tmp_path):
    got = Read(_again(mode, title).read(tmp_path), [_marks(D1=36, D3=30)])
    assert _sure(got, "D3 door") in (None, 2) and (_sure(got, "D3 door") or _least(got, "D3 door") == 2), _all(got)


# ── 3. what stands across a doorway ──────────

@pytest.mark.parametrize("dimensioned", [True, False])
def test_a_threshold_and_a_dimensioned_opening_are_no_window(dimensioned, tmp_path):
    s = Sheet("")

    def one(w):
        def f():
            s.door(w, f'{w}"')
            s.line((0, 0), (w, 0), "door", 0.4)
            s.line((0, -5), (w, -5), "door", 0.4)
            if dimensioned:
                s.line((0, -14), (w, -14), "door", 0.25)
                s.line((0, -17), (0, -11), "door", 0.25)
                s.line((w, -17), (w, -11), "door", 0.25)
        return f
    _place(s, [one(28), one(30)] * 4)
    got = Read(s.read(tmp_path), [])
    assert got.order.get(_wide(28)) == 4 and got.order.get(_wide(30)) == 4, _all(got)
    assert not _said(got, "may be windows")


@pytest.mark.parametrize("post", [4, 6])
@pytest.mark.parametrize("mode", ["doors", "ncs"])
def test_two_singles_with_a_post_between_are_no_sure_pair(post, mode, tmp_path):
    s = Sheet(mode)

    def twin():
        g = 72 + post
        for x0, x1 in ((-60, 0), (36, 36 + post), (g, g + 60)):     # the walls: one heavy line, the post with them
            s.line((x0, -2.5), (x1, -2.5), "wall", 7.5)
        s.leaf((0, 0), 90, 36, -1)
        s.arc((0, 0), 36, 0, 90)
        s.leaf((g, 0), 90, 36, 1)
        s.arc((g, 0), 36, 180, 90)
        s.text(18, 22, '36"')
        s.text(g - 18, 22, '36"')
    _place(s, [twin] * 2 + [lambda: s.door(36, '36"')] * 2)
    got = Read(s.read(tmp_path), [])
    assert not [w for w in got.order if "pair" in w], _all(got)
    assert _sure(got, _wide(36)) in (None, 6), _all(got)


@pytest.mark.parametrize("mode", ["", "ncs"])
def test_two_doors_of_two_rooms_with_a_long_partition_between_are_two_doors(mode, tmp_path):
    s = Sheet(mode)

    def mirrored(w=30, part=4.5):
        g = 2 * w + part
        s.wall(-30, 0)
        s.wall(g, g + 30)
        s.wall(w, w + part, -5, 60)
        s.leaf((0, 0), 90, w, -1)
        s.arc((0, 0), w, 0, 90)
        s.leaf((g, 0), 90, w, 1)
        s.arc((g, 0), w, 180, 90)
        s.text(w / 2 + 1, 14, f'{w}"')
        s.text(1.5 * w + part - 1, 14, f'{w}"')
    _place(s, [lambda: s.door(36, '36"')] * 4 + [mirrored] * 3)
    got = Read(s.read(tmp_path), [])
    assert _sure(got, _wide(30)) == 6 and _sure(got, _wide(36)) == 4, _all(got)
    assert not _said(got, "stand in one doorway")


# ── 4. doors that slide on the face of the wall, and double folding doors ──────────

SPOTS = {"half": ((-20, 17), (55, 92)), "open": ((-38, -1), (73, 110)), "shut": ((-1, 36), (36, 73))}


def _two_barn(s, at, tag=None, text=None, track=True):
    s.walls(72, run=70)
    for x0, x1 in SPOTS[at]:
        s.poly([(x0, 1.5), (x1, 1.5), (x1, 3.2), (x0, 3.2)], "door", 0.5)
    if track:
        s.line((-38, 4), (110, 4), "door", 0.25)
    if tag:
        s.oval(36, 16, tag)
    if text:
        s.text(36, 16, text)


@pytest.mark.parametrize("track", [True, False])
@pytest.mark.parametrize("at", sorted(SPOTS))
def test_two_panels_on_the_wall_face_are_told(at, track, tmp_path):
    s = Sheet("")
    _place(s, _d1(s, 6) + [lambda: _two_barn(s, at, "D2", None, track)] * 3)
    got = Read(s.read(tmp_path), [_marks(D1=36, D2=72)])
    assert _sure(got, "D1 door") == 6, _all(got)
    assert (got.order.get("D2 door") or _least(got, "D2 door")) == 3, _all(got)
    assert not _said(got, "no door is drawn at")
    s = Sheet("")
    _place(s, [lambda: s.door(36, '36"')] * 6 + [lambda: _two_barn(s, at, None, '72"', track)] * 3)
    got = Read(s.read(tmp_path, "b"), [])
    assert _sure(got, _wide(36)) in (None, 6), _all(got)
    assert sum(got.order.values()) + sum(got.at_least_widths.values()) + got.named >= 9, _all(got)


def _two_folds(s, w, text=None, tag=None, pen=None):
    """Two folding doors that meet, their panels as single lines or as slabs."""
    s.walls(w)
    p, a = w / 4, math.radians(60)
    c = 2 * p * math.cos(a)
    if pen:
        for x, d in ((0, 1), (w, -1)):
            s.line((x, 0), (x + d * c / 2, p * math.sin(a)), "door", pen)
            s.line((x + d * c / 2, p * math.sin(a)), (x + d * c, 0), "door", pen)
    else:
        s.leaf((0, 0), 60, p, 1)
        s.leaf((c, 0), 120, p, -1)
        s.leaf((w - c, 0), 60, p, 1)
        s.leaf((w, 0), 120, p, -1)
    s.says(w / 2, w * 0.24 + 7, text, tag)


@pytest.mark.parametrize("mode", ["doors", "ncs"])
def test_one_tagged_double_folding_door_is_one_door(mode, tmp_path):
    s = Sheet(mode)
    _place(s, _d1(s, 5) + [lambda: _two_folds(s, 60, None, "D2")] * 2)
    got = Read(s.read(tmp_path), [_list(D1=36, D2=60)])
    assert (got.order.get("D2 door") or _least(got, "D2 door")) == 2, _all(got)
    assert not _said(got, "have no tag"), _all(got)


@pytest.mark.parametrize("turn", [0, 90])
@pytest.mark.parametrize("pen", [None, 0.6])
@pytest.mark.parametrize("mode", ["doors", "ncs"])
def test_double_folding_doors_are_named_and_stop_no_other_door(mode, pen, turn, tmp_path):
    s = Sheet(mode)
    _place(s, [lambda: s.door(36, '36"')] * 4)
    for k in range(2):
        s.cell(400 + 500 * k, 1000, turn)
        _two_folds(s, 48, '48"', None, pen)
    got = Read(s.read(tmp_path), [])
    assert _sure(got, _wide(36)) in (None, 4), _all(got)
    if not _said(got, "were not counted here"):
        assert (got.order.get(_wide(36)) or _least(got, _wide(36))) == 4 and got.named + got.confirmed >= 6, _all(got)


def test_a_tagged_overhead_door_is_not_said_to_be_undrawn(tmp_path):
    s = Sheet("")

    def coil(w=96):
        s.walls(w)
        for k in range(12):
            s.line((8 * k, -2.5), (8 * k + 5, -2.5), "door", 0.5)
        for k in range(20):
            s.line((5 * k, 9), (5 * k + 3, 9), "door", 0.2)
        s.oval(w / 2, 22, "D2")
    _place(s, _d1(s, 5) + [coil])
    got = Read(s.read(tmp_path), [_list(D1=36, D2=96)])
    assert not _said(got, "no door is drawn"), _all(got)
    assert (got.order.get("D2 door") or _least(got, "D2 door")) == 1 or _said(got, "D2 (1): no door could be read"), _all(got)
    assert _sure(got, "D1 door") == 5, _all(got)


# ── 5. leaves with no swing ──────────

@pytest.mark.parametrize("walls", ["heavy", "two lines"])
@pytest.mark.parametrize("mode", ["", "ncs"])
def test_doors_drawn_as_a_leaf_only_are_told(mode, walls, tmp_path):
    s = Sheet(mode)

    def one():
        if walls == "heavy":
            s.line((-40, -2.5), (0, -2.5), "wall", 7.5)
            s.line((36, -2.5), (76, -2.5), "wall", 7.5)
        else:
            s.walls(36)
        s.leaf((0, 0), 90, 36, -1)
        s.text(18, 21, '36"')
    _place(s, [one] * 6)
    got = Read(s.read(tmp_path), [])
    assert _sure(got, _wide(36)) in (None, 6), _all(got)
    assert _sure(got, _wide(36)) or _said(got, "were not counted here") or _said(got, '36" (6): these doors have no swing'), _all(got)


@pytest.mark.parametrize("mode", MODES)
def test_leaves_of_two_rooms_with_wall_between_are_no_pair(mode, tmp_path):
    s = Sheet(mode)

    def rooms(w=44, wall=6):
        g = 2 * w + wall
        s.wall(-30, 0)
        s.wall(w, w + wall)
        s.wall(g, g + 30)
        s.wall(w + 0.5, w + wall - 0.5, 0, 70)
        s.leaf((0, 0), 90, w, -1)
        s.leaf((g, 0), 90, w, 1)
        s.text(w / 2, 24, "3'-8\"")
        s.text(g - w / 2, 24, "3'-8\"")
    _place(s, [rooms] * 3)
    got = Read(s.read(tmp_path), [])
    assert not [w for w in got.order if "pair" in w] and _sure(got, _wide(44)) in (None, 6), _all(got)
    assert got.order or got.at_least_widths or got.named or _said(got, "were not counted here"), _all(got)


# ── 6. marks and their tags ──────────

@pytest.mark.parametrize("layer", ["A-DOOR-IDEN", "A-DOOR-TAG", "A-DOOR-TAGS", "A-DOOR-NUMB", "DOOR TAGS", "A-ANNO-SYMB"])
def test_a_tag_is_read_on_a_layer_named_for_door_tags_and_else_the_truth_is_said(layer, tmp_path):
    s = Sheet("ncs", layers=dict(NCS, iden=layer))
    _place(s, _d1(s, 8))
    got = Read(s.read(tmp_path), [_marks(D1=36)])
    assert not _said(got, "no symbol was found on the drawing"), _all(got)
    if layer.startswith("A-DOOR"):
        assert _sure(got, "D1 door") == 8, _all(got)
    else:
        assert not got.order and _said(got, "the plan shows 8 tags"), _all(got)


def test_a_room_and_door_number_with_a_hyphen_is_a_mark(tmp_path):
    marks = [f"10{k}-1" for k in range(1, 7)]
    s = Sheet("ncs")
    _place(s, [(lambda m: lambda: s.door(36, None, m))(m) for m in marks])
    got = Read(s.read(tmp_path), [schedule({m: "3'-0\"" for m in marks})])
    assert not _said(got, "no item numbers") and not _said(got, "have no tag"), _all(got)
    assert sum(got.order.values()) == 6, _all(got)


def test_the_cells_of_one_tag_are_not_joined_into_a_mark(tmp_path):
    s = Sheet("ncs")
    marks = [f"30{k}-1" for k in range(1, 7)]

    def one(mark):
        def f():
            s.door(36)
            c = s.at(18, 24)
            iden = s.layers["iden"]
            s.page.draw_rect(fitz.Rect(c.x - 15, c.y - 9, c.x + 15, c.y + 9), color=(0, 0, 0), width=0.6, oc=iden)
            s.page.draw_line((c.x - 15, c.y), (c.x + 15, c.y), color=(0, 0, 0), width=0.4, oc=iden)
            s.page.draw_line((c.x, c.y), (c.x, c.y + 9), color=(0, 0, 0), width=0.4, oc=iden)
            for x, y, t in ((0, -2, mark), (-7.5, 7, "A"), (7.5, 7, "3")):
                s.page.insert_text((c.x + x - fitz.get_text_length(t, fontsize=6) / 2, c.y + y), t, fontsize=6, oc=iden)
        return f
    _place(s, [one(m) for m in marks])
    got = Read(s.read(tmp_path), [schedule({m: "3'-0\"" for m in marks})])
    wrong = [w for w in got.order if not any(w.startswith(f"{m} ") or f" {m} " in w for m in marks) and "no tag" not in w]
    assert not wrong, _all(got)


def test_a_house_shaped_frame_is_no_hexagon():
    from lib.plan_tag_symbols import shape_of
    hexagon = [(12 * math.cos(math.radians(60 * k)), 12 * math.sin(math.radians(60 * k))) for k in range(6)]
    house = [(-10, -8), (10, -8), (10, 5), (0, 13), (-10, 5)]

    def seen(points):
        page = fitz.open().new_page()
        page.draw_polyline([(100 + x, 100 + y) for x, y in points + points[:1]], width=0.6)
        d = page.get_drawings()[0]
        return shape_of(d["items"], d["rect"])
    assert seen(hexagon) == "hexagon" and seen(house) != "hexagon"


def test_plain_marks_at_doors_leave_no_mark_silent(tmp_path):
    """The marks under a line, the folding doors drawn with single pen lines: none is said to have no tag, none is dropped."""
    s = Sheet("")

    def fold(w=30):
        s.walls(w)
        s.line((0, 0), (w / 4, w / 2 * 0.866), "door", 0.6)
        s.line((w / 4, w / 2 * 0.866), (w / 2, 0), "door", 0.6)
        s.text(w / 2, 24, "2B")
        s.line((w / 2 - 6, 28), (w / 2 + 6, 28), "iden", 0.4)
    _place(s, [lambda: s.door(36, "1D")] * 3 + [fold] * 2)
    got = Read(s.read(tmp_path), [schedule({"1D": "3'-0\"", "2B": "2'-6\""})])
    assert _sure(got, "Door type 2B") in (None, 2) and _said(got, "2B") or _sure(got, "Door type 2B"), _all(got)
    assert not _said(got, "is drawn on any floor plan"), _all(got)


def test_a_dimension_line_that_ends_at_a_tag_is_no_leader(tmp_path):
    """The tag in its own door's swing, a dimension line from it to the next room with ticks and its feet and inches."""
    from lib import plan_door_leaves as leaves
    s = Sheet("ncs")
    a, b = (30, 26), (150, 26)
    s.cell(400, 400)
    s.line(a, b, "iden", 0.3)
    for x, _y in (a, b):
        s.line((x - 2, 24), (x + 2, 28), "iden", 0.5)
    s.text(90, 22, "10'-0\"", 7)
    s.line((30, 80), (150, 80), "iden", 0.3)                    # a leader as long, that says nothing
    page = s.read(tmp_path)

    def at(p):
        q = s.at(*p)
        return q.x, q.y
    assert leaves._is_dimension(page, at(a), at(b), s.ppi)
    assert not leaves._is_dimension(page, at((30, 80)), at((150, 80)), s.ppi)


# ── 7. letters that stand in no tag of the mark ──────────

def _diamond(s, x, y, words):
    c = s.at(x, y)
    s.page.draw_polyline([(c.x - 15, c.y), (c.x, c.y - 12), (c.x + 15, c.y), (c.x, c.y + 12), (c.x - 15, c.y)], color=(0, 0, 0), width=0.6,
                         oc=s.layers.get("walltag", 0))
    s.page.insert_text((c.x - fitz.get_text_length(words, fontsize=8) / 2, c.y + 3), words, fontsize=8)


def test_a_sheet_that_only_has_the_letters_elsewhere_holds_no_total(tmp_path):
    """W2 is a window on floor 1 and a wall type on the roof, where its letters stand in diamonds."""
    from lib import plan_takeoff_plain as plain
    layers = {"door": "XR|A-Door", "iden": "XR|A-Door-Iden", "glaz": "XR|A-Glaz", "wall": "XR|A-Wall", "win": "XR|A-Window-Iden",
              "walltag": "XR|Wall Tags"}
    one, roof = Sheet("ncs", layers=layers), Sheet("ncs", layers=layers)

    def window():
        one.wall(-40, 0)
        one.wall(48, 88)
        for y in (0, -2.5, -5):
            one.line((0, y), (48, y), "glaz", 0.4)
        c = one.at(24, 16)
        one.page.draw_polyline([fitz.Point(c.x + 12 * math.cos(math.radians(60 * k)), c.y + 12 * math.sin(math.radians(60 * k)))
                                for k in range(7)], color=(0, 0, 0), width=0.6, oc=one.layers["win"])
        one.page.insert_text((c.x - fitz.get_text_length("W2", fontsize=7) / 2, c.y + 2.5), "W2", fontsize=7)
    _place(one, _d1(one, 4) + [window] * 5)
    _place(roof, _d1(roof, 2) + [lambda: _diamond(roof, 40, 20, "W2")] * 4)
    doors, windows = _marks(D1=36), schedule({"W1": "3'-0\"", "W2": "4'-0\""}, name="WINDOW SCHEDULE")
    got = Several(tmp_path, [(one, "A-101.00", "1ST FLOOR PLAN", "floor", {}), (roof, "A-102.00", "ROOF PLAN", "floor", {})], [doors, windows])
    row = next((r for r in got.page.rows if "W2" in r.what), None)
    assert row is not None and row.qty == 5 and row.checked, _all(got)
    # the same roof on a sheet with no layers: its letters are refused there, "not one of them stands in its tag"
    line = next(ln for ln in got.takeoff.lines if ln.tag == "W2" and ln.scope != "Building" and ln.qty)
    why = ("W2 on A-102.00 (filed set): not confirmed - the text layer prints it 4 more time(s) than a tag symbol was read for (0 tag "
           "symbol(s) read, 4 printed outside tables; a tag under a dimension, under another symbol, or in a shape not read)")
    for more, sure in (("; not one of them stands in its tag: 4 in an outline that no tag of its schedule has", True), ("", False)):
        gone = line._replace(qty=None, level="ROOF PLAN", sheets="A-102.00", reason=why + more)
        page = plain.plain(got.takeoff._replace(refused=[*got.takeoff.refused, gone]))
        row = next(r for r in page.rows if "W2" in r.what)
        assert (row.checked and row.qty == 5) is sure, (more, row)
        assert any("W2 on sheet A-102.00" in n.what and ("not in one of its tags" in n.what) is sure for n in page.not_checked), page.not_checked


def test_a_legends_own_row_is_not_asked_for_as_an_unread_tag(tmp_path):
    from lib import plan_openings as popen
    s = Sheet("")
    s.cell(600, 600)
    s.oval(0, 0, "W1")
    s.text(45, 0, "WINDOW TAG")
    for k in range(3):
        _diamond(s, 200 * k, 200, "W1")
    page = s.read(tmp_path)
    at = [s.at(0, 0)] + [s.at(200 * k, 200) for k in range(3)]
    said = popen._stand_elsewhere(page, [(p.x, p.y) for p in at], {"0.90"})
    assert "1 in the legend" in said, said


# ── 8. every other place that prints a door number, and a pass that lost its ledger ──────────

def _eight_tags(mode, more=()):
    """Seven D1 doors, one of them with a tag on each side: eight tags. Four D2."""
    s = Sheet(mode)

    def both():
        s.door(36, None, "D1")
        s.oval(18, -20, "D1")
    return _place(s, _d1(s, 6) + _d1(s, 4, 32, "D2") + [both] + list(more))


@pytest.mark.parametrize("mode", MODES)
def test_a_pass_with_no_ledger_prints_no_sure_door(mode, tmp_path):
    from datetime import datetime, timezone
    from lib import plan_search as ps, plan_set_health as psh, plan_takeoff_export as export, plan_takeoff_plain as plain
    got = Several(tmp_path, [(_eight_tags(mode), "A-101.00", "1ST FLOOR PLAN", "floor", {})], [_marks(D1=36, D2=32)])
    lost = [r for r in got.records if r.get("record_type") != "set_health"] + [
        dict(psh.unavailable(ValueError("x"), datetime.now(timezone.utc)), record_type="set_health")]
    page = plain.plain(export.build(lost, (), {}))
    assert not [r.what for r in page.rows if r.checked], [(r.what, r.qty) for r in page.rows]
    assert not ps.answer_is_grounded("There are 8 D1 doors.", lost, intent="count")[0]


@pytest.mark.parametrize("mode", MODES)
def test_the_other_door_sentences_say_what_the_takeoff_says(mode, tmp_path):
    from lib import plan_schedule_conflicts as conflicts, plan_set_questions as psq
    got = Several(tmp_path, [(_eight_tags(mode), "A-101.00", "1ST FLOOR PLAN", "floor", {})], [_marks(D1=36, D2=32)])
    health = [r for r in got.records if r.get("record_type") == "set_health"]
    for r in got.rows:                      # (a person looked at the counts: only what the doors do not prove holds one open)
        r["payload"]["looked"] = True
    counts = conflicts.counts_of(got.rows, health)
    assert "at least 7" in conflicts._doors_words(["D1"], counts), conflicts._doors_words(["D1"], counts)
    assert "at least" not in conflicts._doors_words(["D2"], counts)
    got = Several(tmp_path, [(_eight_tags(mode), "A-101.00", "1ST FLOOR PLAN", "floor", {}),
                             (_eight_tags(mode), "A.1.2", "2ND FLOOR PLAN", "refused", {})], [_marks(D1=36, D2=32)], name="q")
    health = [r for r in got.records if r.get("record_type") == "set_health"]
    qid = got.summary["set_questions"][0]["id"]
    for r in got.rows:
        r["payload"]["looked"] = True
    said = " ".join(map(str, psq.change_lines({"figures": psq.figures(got.rows, qid, "filed", health), "pages": [1]})))
    assert "D1 doors: at least 7 without it, at least 14 with it" in said and "D2 doors: 4 without it, 8 with it" in said, said


@pytest.mark.parametrize("mode", ["", "ncs"])
def test_counting_a_page_on_an_answer_takes_no_floors_number_away(mode, tmp_path):
    from lib import plan_set_questions as psq

    def sheets():
        a, b = Sheet(mode), Sheet(mode)
        return [(_place(a, _d1(a, 6) + _d1(a, 4, 32, "D2")), "A-101.00", "1ST FLOOR PLAN", "floor", {}),
                (_place(b, _d1(b, 5) + _d1(b, 3, 32, "D2")), "A.1.2", "2ND FLOOR PLAN", "refused", {})]
    lists = [_marks(D1=36, D2=32)]
    asked = Several(tmp_path, sheets(), lists).summary["set_questions"]
    assert asked
    got = Several(tmp_path, sheets(), lists, answers={q["id"]: psq.INCLUDE for q in asked}, name="again")
    assert got.order.get("D1 door") == 11 and got.order.get("D2 door") == 7, _all(got)
    row = next(r for r in got.page.rows if r.what == "D1 door")
    assert sum(q for _f, q in row.floors) == 11, row.floors


# ── 9. the building's number, with doors left out on a floor that has no line of the width ──────────

@pytest.mark.parametrize("mode", ["", "ncs"])
def test_a_width_is_not_sure_for_the_building_while_another_floor_left_some_out(mode, tmp_path):
    a, b = Sheet(mode), Sheet(mode)
    _place(a, [lambda: a.door(30, '30"')] * 4 + [lambda: a.door(36, '36"')] * 3)
    _place(b, [lambda: b.door(36, '36"')] * 3 + [lambda: b.door(30)] * 2)           # drawn as wide, no width printed
    got = Several(tmp_path, [(a, "A-101.00", "1ST FLOOR PLAN", "floor", {}), (b, "A-102.00", "2ND FLOOR PLAN", "floor", {})], [])
    assert _sure(got, _wide(30)) in (None, 6) and _sure(got, _wide(36)) == 6, _all(got)
    row = next(r for r in got.page.rows if r.what.startswith(_wide(30)))
    assert row.minimum and row.qty == 4 and len(row.not_counted) == 1, (row, got.left)
    assert "2 more" in row.minimum_why, row.minimum_why


@pytest.mark.parametrize("mode", ["doors"])
def test_a_persons_answer_makes_only_its_own_doors_sure(mode, tmp_path):
    """Six doors print 36", three print nothing, and two fixed panels 36" long stand on the door layer. The answer is for the
    three; the panels stay in doubt, so the line does too."""
    from lib import plan_takeoff_export as export, plan_takeoff_plain as plain, plan_width_questions as asked
    s = Sheet(mode)

    def panel():
        s.wall(-10, 70)
        s.poly([(20, 0), (21.5, 0), (21.5, 36), (20, 36)], "door", 0.5)
        s.text(34, 18, '36"')
    _place(s, [lambda: s.door(36, '36"')] * 6 + [lambda: s.door(36)] * 3 + [panel] * 2)
    got = Several(tmp_path, [(s, "A-101.00", "1ST FLOOR PLAN", "floor", {})], [])
    qs = asked.every("p", asked.items_of(got.records))
    assert 0 < len(qs) <= 3
    said = {q["group_id"]: {"answer": "yes", "shown": q["shown"], "answered_by_name": "A Person"} for q in qs}
    page = plain.plain(export.build(asked.apply("p", got.records, said), (), {}))
    sure = {r.what: r.qty for r in page.rows if r.checked}
    assert sure.get(_wide(36)) in (None, 9), sure
