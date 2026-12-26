"""What the fourth review of the drawn doors found, each on a drawing made here. First the gate (lib.plan_door_ledger): what
it lets through as confirmed; then the readers. Synthetic drawings only.
Run alone: python -m pytest tests/test_what_the_fourth_review_of_drawn_doors_found.py"""
import io
import sys
from pathlib import Path

import pytest

fitz = pytest.importorskip("fitz")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from door_sheet import MODES, Read, Sheet, schedule  # noqa: E402
from office_plan import Office  # noqa: E402

FEET = {72: "6'-0\"", 44: "3'-8\"", 36: "3'-0\"", 32: "2'-8\"", 30: "2'-6\""}
PLAIN = dict(ppi=1.5, thick=5, wall_as="rect", leaf_as="masked", arc_as="lines", sill=False, frame=False, shape="circle")
W36, W30, W32 = (f'Doors with no tag, by width {w}" doors' for w in (36, 30, 32))
PAIRS = 'Doors with no tag, by width pair of 36" doors'
TAGGED = 'Door tags by width 36" doors'


def _marks(**widths):
    return schedule({m: FEET[w] for m, w in widths.items()})


def _place(s, draws, step=300, across=6):
    for k, draw in enumerate(draws):
        s.cell(300 + step * (k % across), 300 + 400 * (k // across))
        draw()
    return s


def _said(got, words):
    return [x for x in got.left + got.check if words in x]


def _sure(got, what):
    return got.order.get(what)


def _least(got, what):
    return got.at_least_widths.get(what)


def _barn(s, w, text=None, tag=None, off=0.35):
    """A door that slides on the wall's face, partly open."""
    s.walls(w, run=60)
    x = -w * off
    s.poly([(x, 1), (x + w, 1), (x + w, 2.75), (x, 2.75)], "door", 0.5)
    if text:
        s.text(w / 2, 14, text)
    if tag:
        s.oval(w / 2, 14, tag)


class Several:
    """A set of several sheets [(sheet, number, title, "floor" or "refused", more)] through the whole of the pass."""

    def __init__(self, tmp_path, sheets, schedules, sources=None, answers=None, name="sheet"):
        from lib import plan_openings as popen, plan_plan_tags as ppt, plan_search as ps, plan_set_health as psh
        from lib import plan_takeoff_export as export, plan_takeoff_plain as plain
        from lib.plan_glyph_pass import _page_key, mark_typical
        fams, pages, floors, refused, typical = popen.families(schedules), {}, [], [], {}
        for i, (s, number, title, how, more) in enumerate(sheets):
            p = dict({"project_id": "p", "company_id": "c", "file_id": "f", "file_hash": "h", "file_name": "x.pdf",
                      "page_id": f"pg{i}", "page_number": i + 1, "sheet_number": number, "sheet_title": title,
                      "discipline": "architectural", "drawing_track": "filed", "drawing_track_label": None}, **more)
            pages[p["page_id"]] = s.read(tmp_path, f"{name}{i}")
            if how == "floor":
                floors.append({"arch_p": p, "a_sheet": number, "units": {"tags": None, "why": "test"}, "space": None})
            else:
                refused.append((p, "no mechanical partner"))
            if more.get("typical_levels"):
                typical[_page_key(p)] = more["typical_levels"]

        def open_(p):
            return pages[p["page_id"]]
        also = popen.included_pages(refused, "filed", answers or {})
        proof = popen.prove_marks(fams, [open_(p) for p in [f["arch_p"] for f in floors] + also]) if fams else []
        got = popen.run_openings(floors, open_, fams, track="filed", refused=refused, answers=answers or {})
        self.summary, self.rows = got["summary"], got["rows"]
        if typical:
            mark_typical(self.rows, typical)
        for i, r in enumerate(self.rows):
            r["ordinal"] = i
        items = ppt.census(floors + list(got.get("also_read") or []), open_, schedules, fams, track="filed")
        health = psh.dedupe(list(got["health"]) + list(proof or []) + items)
        recs = list(self.rows) + [dict(x, record_type="set_health") for x in health]
        for name, f in fams.items():
            c = ps.glyph_census("family", "p", list(pages), 0, family=name, tags=f["tags"], qty={}, track="filed", scope=ps.OPENING)
            c["count"] = sum(1 for r in self.rows if ps.glyph_in_census(r, c))
            recs.append(c)
        c = ps.glyph_census("refusals", "p", list(pages), 0, track="filed", scope=ps.OPENING)
        c["count"] = sum(1 for r in self.rows if ps.glyph_in_census(r, c))
        self.records = recs + [c]
        self.takeoff = export.build(self.records, (), sources or {})
        self.page = plain.plain(self.takeoff)

    order, left, check, at_least_widths = Read.order, Read.left, Read.check, Read.at_least_widths


# ── 1. the gate: what it may not let through as confirmed ─────────────────────

@pytest.mark.parametrize("mode", MODES)
def test_a_mark_printed_at_doors_as_plain_text_is_no_confirmed_number(mode, tmp_path):
    """Three D1 doors: one mark stands in a tag, the marks of the other two are plain text (their outline was not drawn)."""
    s = Sheet(mode)
    _place(s, [lambda: s.door(36, None, "D1")] + [lambda: s.door(36, "D1")] * 2 + [lambda: s.door(30, None, "D2")] * 2)
    got = Read(s.read(tmp_path), [_marks(D1=36, D2=30)])
    assert _sure(got, "D1 door") in (None, 3), (got.order, got.left)
    assert _sure(got, "D2 door") == 2, (got.order, got.left)


@pytest.mark.parametrize("shape", ("circle", "box", "hexagon"))
@pytest.mark.parametrize("mode", ("none", "ncs"))
def test_a_tag_over_a_fixture_is_one_tag(mode, shape, tmp_path):
    """The tag of a pocket door is drawn over a tank's box: one printed mark is one tag, and the pair beside it has none."""
    s = Office(mode, **dict(PLAIN, shape=shape))

    def pocket():
        s.band(-60, 0)
        s.band(30, 60)
        s.draw("pocket", 30, 30, 1)
        s.outline([(1, 11), (33, 11), (33, 27), (1, 27)], "fix")
        s.tag(17, 19, "C", shape)
        s.cell(s.origin[0] + 150, s.origin[1])
        s.band(-40, 0)
        s.band(48, 90)
        s.draw("pair", 24, 48, 1)

    def single():
        s.band(-40, 0)
        s.band(36, 76)
        s.draw("single", 36, 36, 1)
        s.tag(18, 16, "A", shape)
    _place(s, [pocket] + [single] * 3)
    got = Read(s.read(tmp_path), [_marks(A=36, C=30)])
    counted = {r.what: r.qty for r in got.page.rows if r.qty}
    assert (counted.get("Type C door") or counted.get("Type C door (at least)") or 0) <= 1, (got.order, got.left)
    assert _sure(got, "Type A door") == 3, (got.order, got.left)


@pytest.mark.parametrize("mode", MODES)
def test_a_sliders_tag_does_not_take_the_swing_door_beside_it(mode, tmp_path):
    s = Sheet(mode)

    def two():
        _barn(s, 44, None, "D2")
        o = s.origin
        s.cell(o[0] + 125, o[1] + 20, 90)
        s.door(36)
        s.cell(*o)
    _place(s, [two] + [lambda: s.door(36, None, "D1")] * 4)
    got = Read(s.read(tmp_path), [_marks(D1=36, D2=44)])
    assert _sure(got, "D1 door") in (None, 4), (got.order, got.left)
    assert _said(got, "has no tag"), ("the untagged swing door is named", got.order, got.left)


@pytest.mark.parametrize("dash", ("[6 3] 0", None))
@pytest.mark.parametrize("mode", MODES)
def test_a_line_through_the_middle_of_a_pair_makes_no_two_doors(mode, dash, tmp_path):
    s = Sheet(mode)

    def pair():                                             # (its width stands on the wall's other side)
        s.pair(36)
        s.text(36, -14, "PR. 3'-0\" x 7'-0\"", 6)

    def crossed():
        pair()
        s.page.draw_line(s.at(36, -55), s.at(36, 110), color=(0, 0, 0), width=0.8, dashes=dash)
    _place(s, [crossed] + [pair] * 2 + [lambda: s.door(36, "3'-0\"")] * 2)
    got = Read(s.read(tmp_path))
    assert _sure(got, PAIRS) in (None, 3) and _sure(got, W36) in (None, 2), (got.order, got.left)
    assert (_least(got, PAIRS) or 0) <= 3 and (_least(got, W36) or 0) <= 2, (got.at_least_widths, got.left)


@pytest.mark.parametrize("mode", ("none", "ncs", "arch"))
@pytest.mark.parametrize("marks", (("10", "11"), ("A", "B"), ("D1", "D2")))
def test_the_second_line_of_a_tag_is_no_mark(mode, marks, tmp_path):
    """A mark over its hardware set: the doors are the mark's, and the set is no type that the schedule left out."""
    s = Office(mode, **PLAIN)

    def one(w, mark, hw):
        def draw():
            s.band(-40, 0)
            s.band(w, w + 40)
            s.draw("single", w, w, 1)
            s.tag(w / 2, 16, hw, "circle", over=mark)
        return draw
    _place(s, [one(36, marks[0], f"H{k % 3 + 1}") for k in range(4)] + [one(30, marks[1], f"H{k % 3 + 1}") for k in range(3)])
    got = Read(s.read(tmp_path), [_marks(**{marks[0]: 36, marks[1]: 30})])
    assert not any("H1" in w or "H2" in w or "H3" in w for w in (*got.order, *got.left)), (got.order, got.left)
    assert sorted(got.order.values()) == [3, 4] or marks[0] == "10" and mode == "none" and not got.order, (got.order, got.left)


@pytest.mark.parametrize("mode", ("ncs", "arch"))
def test_a_window_with_a_door_marks_letter_is_no_door(mode, tmp_path):
    """Doors A and B; the windows are marked A and B too, in a circle on the windows' own layer."""
    s = Office(mode, **dict(PLAIN, shape="box"))

    def one(w, mark, hw):
        def draw():
            s.band(-40, 0)
            s.band(w, w + 40)
            s.draw("single", w, w, 1)
            s.tag(w / 2, 16, hw, "circle", over=mark)
        return draw

    def window(mark):
        def draw():
            s.band(-40, 0)
            s.band(60, 100)
            for y in (0, -2.5, -5):
                s.line((0, y), (60, y), "glaz", 0.4)
            s.tag(30, 18, mark, "circle", "glaz tag")
        return draw
    _place(s, [one(36, "A", "H1")] * 3 + [one(30, "B", "H2")] * 2 + [window("A"), window("A"), window("B")])
    got = Read(s.read(tmp_path), [_marks(A=36, B=30)])
    assert (_sure(got, "Type A door") or 3, _sure(got, "Type B door") or 2) == (3, 2), (got.order, got.left)
    assert not got.at_least_widths.get("Type A door", 0) > 3, (got.at_least_widths, got.left)


@pytest.mark.parametrize("mode", ("", "ncs"))
def test_a_plan_that_draws_part_of_the_floor_again_adds_no_door(mode, tmp_path):
    s = Sheet(mode)
    _place(s, [lambda: s.door(36, None, "D1")] * 6 + [lambda: s.door(30, None, "D3")] * 2)
    page = s.page
    page.insert_text((300, 870), "2ND FLOOR PLAN", fontsize=14)
    page.insert_text((300, 884), "SCALE: 1/4\" = 1'-0\"", fontsize=9)
    page.draw_rect(fitz.Rect(300, 1080, 1400, 1500), color=(0, 0, 0), width=0.8)
    for k in range(2):
        s.cell(450 + 500 * k, 1200)
        s.door(30, None, "D3")
    page.insert_text((300, 1530), "ENLARGED TOILET PLAN", fontsize=14)
    page.insert_text((300, 1544), "SCALE: 1/4\" = 1'-0\"", fontsize=9)
    got = Read(s.read(tmp_path), [_marks(D1=36, D3=30)])
    assert _sure(got, "D1 door") == 6, (got.order, got.left)
    assert _sure(got, "D3 door") in (None, 2) and (_least(got, "D3 door") or 2) == 2, (got.order, got.at_least_widths)
    assert _said(got, "draws a part of the floor again"), got.left


def test_a_door_drawn_otherwise_than_a_marks_own_holds_no_number(tmp_path):
    """Closet pairs with no tag stand near the tags of single doors: they are not of that type, and the mark is sure."""
    s = Sheet("")

    def beside():
        s.door(36, None, "D1")
        o = s.origin
        s.cell(o[0] + 12, o[1] + 118, 0)
        s.pair(18)
        s.cell(*o)
    _place(s, [beside] * 3 + [lambda: s.door(36, None, "D1")] * 2)
    got = Read(s.read(tmp_path), [_marks(D1=36)])
    assert _sure(got, "D1 door") == 5, (got.order, got.at_least_widths, got.left)


# ── 2. the gate over every page and every way out ─────────────────────────────

def _floor(mode, w, mark, n, twice=True, more=None):
    """`n` doors of a mark, one of them with its tag on each side of the wall."""
    s = Sheet(mode)
    _place(s, [lambda: s.door(w, None, mark)] * n)
    s.cell(300, 300)
    if twice:
        s.oval(18, -20, mark)
    if more:
        s.cell(300, 1100)
        s.door(more, f'{more}"')
    return s


@pytest.mark.parametrize("mode", ("", "ncs"))
def test_a_page_with_a_borrowed_number_passes_the_gate(mode, tmp_path):
    src = {"f": {"file_name": "x.pdf", "unnumbered": {1: {"sheet": "A-101.00", "set": "a later set", "title": "1st Floor Plan"}}}}
    sheets = [(_floor(mode, 36, "D1", 6), "A-101.00", "1ST FLOOR PLAN", "floor", {})]
    got = Several(tmp_path, sheets, [_marks(D1=36)], sources=src)
    assert "D1 door" not in got.order and _least(got, "D1 door") == 6, (got.order, got.at_least_widths, got.left)


@pytest.mark.parametrize("mode", ("", "ncs"))
def test_a_page_a_person_included_passes_the_gate(mode, tmp_path):
    from lib import plan_set_questions as psq

    def sheets():
        return [(_floor(mode, 36, "D1", 6, False), "A-101.00", "1ST FLOOR PLAN", "floor", {}),
                (_floor(mode, 36, "D3", 5, more=32), "A.1.2", "2ND FLOOR PLAN", "refused", {})]
    asked = Several(tmp_path, sheets(), [_marks(D1=36, D3=36)]).summary["set_questions"]
    got = Several(tmp_path, sheets(), [_marks(D1=36, D3=36)], answers={q["id"]: psq.INCLUDE for q in asked},
                  name="again")
    assert asked and "D3 door" not in got.order and _least(got, "D3 door") == 5, (got.order, got.at_least_widths, got.left)
    assert got.order.get(W32) == 1, ("its door with no tag is counted", got.order, got.left)


@pytest.mark.parametrize("mode", ("", "ncs"))
def test_the_chat_and_the_file_say_the_gates_number(mode, tmp_path):
    from openpyxl import load_workbook

    from lib import plan_search as ps, plan_takeoff_export as export
    got = Several(tmp_path, [(_floor(mode, 36, "D1", 7), "A-101.00", "1ST FLOOR PLAN", "floor", {})], [_marks(D1=36)])

    def grounded(text):
        said = ps.answer_is_grounded(text, got.records, intent="count")
        return said[0] if isinstance(said, tuple) else said
    assert not grounded("There are 8 D1 doors.") and not grounded("There are 7 D1 doors.")
    assert grounded("There are at least 7 D1 doors.")
    book = load_workbook(io.BytesIO(export.write(got.takeoff)))
    cells = [c for ws in book for r in ws.iter_rows(values_only=True) if r and any("D1" == str(c) or "D1 door" in str(c) for c in r)
             for c in r if isinstance(c, (int, float))]
    assert cells and 8 not in cells and 7 in cells, cells


@pytest.mark.parametrize("mode", ("", "ncs"))
def test_a_sheet_whose_read_failed_confirms_nothing(mode, tmp_path, monkeypatch):
    from lib import plan_plan_tags as ppt
    real, calls = ppt.page_read, []

    def read(page, *a, **k):
        calls.append(1)
        if len(calls) == 2:
            raise ValueError("x")
        return real(page, *a, **k)
    monkeypatch.setattr(ppt, "page_read", read)
    got = Several(tmp_path, [(_floor(mode, 36, "D1", 6, False), "A-101.00", "1ST FLOOR PLAN", "floor", {}),
                             (_floor(mode, 36, "D3", 5), "A-102.00", "2ND FLOOR PLAN", "floor", {})], [_marks(D1=36, D3=36)])
    assert len(calls) >= 2 and "D3 door" not in got.order, (got.order, got.left)


# ── 3. a true reason, once ────────────────────────────────────────────────────

def test_marks_counted_by_their_tags_have_a_number(tmp_path):
    """"Counted by its tag" is said only of a tag that a number holds."""
    import re
    for k, mode in enumerate(MODES):
        s = Sheet(mode)
        _place(s, [lambda: s.door(36, "D1")] * 3 + [lambda: s.door(32, "D2")] * 3)
        got = Read(s.read(tmp_path, f"s{k}"), [_marks(D1=36, D2=32)])
        said = {m.group(1) for x in got.left if (m := re.match(r"(\S+) \(\d+\): .*counted by (?:its|their) tag", x))}
        rows = " ".join(r.what for r in got.page.rows if r.qty)
        assert all(m in rows for m in said), (mode, said, got.order, got.left)


def test_a_mark_that_plans_print_is_not_said_to_be_on_no_plan(tmp_path):
    for k, mode in enumerate(("", "doors")):
        s = Sheet(mode)
        _place(s, [lambda: s.door(36, "D1")] * 4 + [lambda: s.door(32, "D2")] * 2)
        got = Read(s.read(tmp_path, f"s{k}"), [_marks(D1=36, D2=32)])
        assert not _said(got, "no door tag for it is drawn"), (mode, got.order, got.left)


@pytest.mark.parametrize("mode", ("ncs", "arch"))
def test_one_untagged_door_takes_no_sure_number_of_another_size(mode, tmp_path):
    s = Office(mode, **PLAIN)

    def one(w, tag=None):
        def draw():
            s.band(-40, 0)
            s.band(w, w + 40)
            s.draw("single", w, w, 1)
            if tag:
                s.tag(w / 2, 16, tag, "circle")
        return draw
    _place(s, [one(44, "D1")] * 4 + [one(30)])
    got = Read(s.read(tmp_path), [_marks(D1=44)])
    assert _sure(got, "D1 door") == 4 and _said(got, "has no tag"), (got.order, got.left)


@pytest.mark.parametrize("mode", MODES)
def test_a_door_that_slides_on_the_walls_face_is_counted_or_named(mode, tmp_path):
    s = Sheet(mode)
    _place(s, [lambda: s.door(36, '36"')] * 6 + [lambda: _barn(s, 36, '36"')] * 3)
    got = Read(s.read(tmp_path))
    assert _sure(got, W36) == 6, (got.order, got.at_least_widths, got.left)
    assert _said(got, "3 doors have no tag") and _said(got, "slides along the face of the wall"), got.left


def test_the_line_across_a_sliders_doorway_is_no_second_door(tmp_path):
    """The threshold on the door layer, and an arc of something else that ends at the panel."""
    s = Sheet("ncs")

    def draw():
        _barn(s, 44, None, None, 0.5)
        s.line((0, -2.5), (44, -2.5), "door", 0.25)
    _place(s, [lambda: s.door(36, '36"')] * 3 + [draw] * 2)
    got = Read(s.read(tmp_path))
    assert _said(got, "2 doors have no tag") and not _said(got, "on the door layer"), got.left


def test_a_wall_types_diamond_beside_a_door_is_not_its_tag(tmp_path):
    """Schedule types 1 and 2; the plan prints 1 only in the wall types' diamonds."""
    s = Sheet("")

    def diamond(x, y, t):
        s.outline([(x - 9, y), (x, y - 9), (x + 9, y), (x, y + 9)], "note")
        s.text(x, y, t, 7)
    _place(s, [lambda: s.door(30, '30"')] * 5 + [lambda: (s.door(30), diamond(15, 24, "1"))])
    got = Read(s.read(tmp_path), [schedule({"1": FEET[36], "2": FEET[32]})])
    assert not _said(got, "1 (1): the door at this tag"), got.left


def test_strokes_of_a_hatch_are_no_swing():
    """Four strokes that lie near one circle, one of them askew of it: a hatch, not the dashes of an arc."""
    import math

    from lib import plan_door_leaves as dl

    class Page:
        def __init__(self, askew):
            r, items = 24.7, []
            for a, n, off in ((91, 0.6, 0), (84, 3.9, 0), (69, 0.7, askew), (57, 0.6, 0), (52, 0.65, 0)):
                t = math.radians(a)
                x, y, d = 100 + r * math.cos(t), 100 - r * math.sin(t), t - math.pi / 2 + math.radians(off)
                u = (math.cos(d) * n / 2, -math.sin(d) * n / 2)
                items.append(((x - u[0], y - u[1]), (x + u[0], y + u[1])))
            items.append(((100, 100), (100, 75.3)))
            self.drawings = [{"layer": "", "colour": (0, 0, 0), "rect": (min(p[0], q[0]), min(p[1], q[1]), max(p[0], q[0]),
                                                                       max(p[1], q[1])), "items": [("l", p, q)]} for p, q in items]
    assert len(dl.swings(Page(0), 1.125)) == 1 and dl.swings(Page(14), 1.125) == []


def test_letters_in_a_detectors_octagon_are_no_tags_to_count_by_hand(tmp_path):
    """D9 is a listed door that this floor does not have; an octagon on another layer prints it, and so does a note away
    from every door."""
    import math

    from lib import plan_openings as popen
    s = Sheet("", layers={"door": "XR|A-Door", "iden": "XR|A-Door-Iden", "wall": "XR|A-Wall", "area": "XR|A-Area-Iden"})
    _place(s, [lambda: s.door(36, None, "D1")] * 4)
    s.cell(500, 1000)
    s.outline([(11 * math.cos(math.radians(22.5 + 45 * k)), 11 * math.sin(math.radians(22.5 + 45 * k))) for k in range(8)], "area")
    s.text(0, 0, "D9", 6)
    s.text(300, 150, "D9", 6)
    page = s.read(tmp_path)
    said = popen._stand_elsewhere(page, [(500, 1000), (950, 1225)], set())
    assert "1 in an outline that no tag of its schedule has" in said and "1 as text away from every door" in said, said
    s.cell(300, 300)
    assert popen._stand_elsewhere(page, [(327, 330)], set()) == ""             # (a door's own tag)


# ── 4. typical sheets ─────────────────────────────────────────────────────────

def test_the_building_line_of_a_typical_sheet_tells_every_floors_doors(tmp_path):
    """One sheet for three floors, 2 of its doors left out: the building's line says 6."""
    s = Sheet("")
    _place(s, [lambda: s.door(30, '30"')] * 5 + [lambda: s.door(30)] * 2)
    got = Several(tmp_path, [(s, "A-102.00", "2ND, 3RD AND 4TH FLOOR PLAN", "floor", {"typical_levels": ["2", "3", "4"]})], [])
    row = next(r for r in got.page.rows if r.what.startswith(W30))
    assert row.minimum and row.qty == 15 and "6 more" in str(row), row


@pytest.mark.parametrize("title, floors", [("4TH-6TH FLOOR PLAN", ["4", "5", "6"]), ("9TH-10TH FLOOR PLAN", ["9", "10"]),
                                           ("SECOND THRU FIFTH FLOOR PLAN", ["2", "3", "4", "5"]), ("2ND & 4TH FLOOR PLAN", ["2", "4"])])
def test_a_title_for_a_run_of_floors_names_each(title, floors):
    from lib.plan_takeoff_plain import floor_keys
    assert floor_keys(title) == floors


# ── 5. the ledger itself, on doors given as they are read ─────────────────────

PPI = 1.5


def _drawn(x, w=36.0, tags=(), gaps=None, **more):
    leaf = {"a": (x, 0.0), "b": (x, w * PPI), "len": w * PPI, "hinge": (x, 0.0)}
    return dict({"leaves": [leaf], "n": 1, "kind": None, "centre": (x, w * PPI / 2), "box": (x, 0.0, x, w * PPI), "drawn_in": w,
                 "width_in": None, "sliding": False, "gaps": [w + 1] if gaps is None else gaps, "wall_gaps": [], "on_layer": False,
                 "tags": list(tags)}, **more)


def _held(found, entries, **more):
    from lib import plan_door_ledger as pdl
    got = pdl.of_sheet(found, entries, ppi=PPI, **dict({"read": True}, **more))
    return got, {tuple(r["row"]): r for r in got["rows"]}


def test_a_width_printed_inside_a_marks_tag_counts_no_second_door():
    """The tag C over 32" took the door beside it, and its own door had the 32" for its printed width: one door, counted twice."""
    from lib import plan_door_ledger as pdl
    box = (90.0, 40.0, 110.0, 60.0)
    tag = {"text": "C", "x": 100.0, "y": 46.0, "box": box}
    inside = _drawn(130.0, 32.0, width_in=32, prints_at=[(100.0, 55.0)])
    entries = [pdl.entry(("mark", "C"), (100.0, 46.0), box), pdl.entry(("untagged", 1, 32), inside["box"][:2], inside["box"], words='32"')]
    got, rows = _held([_drawn(80.0, tags=[tag]), inside], entries)
    assert rows[("untagged", 1, 32)]["proven"] == 0, rows
    outside = dict(inside, prints_at=[(140.0, 80.0)])
    got, rows = _held([_drawn(40.0, tags=[tag]), dict(outside, centre=(400.0, 27.0), box=(400.0, 0.0, 400.0, 48.0), leaves=[
        dict(inside["leaves"][0], a=(400.0, 0.0), b=(400.0, 48.0), hinge=(400.0, 0.0))])],
        [entries[0], pdl.entry(("untagged", 1, 32), (400.0, 0.0), (400.0, 0.0, 400.0, 48.0), words='32"')])
    assert not rows, rows


def test_most_marks_with_nothing_at_them_say_the_sheet_is_not_read():
    """A sheet whose doors cannot be read keeps the count of its tags. One mark alone with nothing near is still held."""
    from lib import plan_door_ledger as pdl

    def run(near, bare):
        spots = [(300.0 * k, 40.0) for k in range(near)] + [(300.0 * k, 5000.0) for k in range(bare)]
        return _held([_drawn(300.0 * k + 20) for k in range(near)], [pdl.entry(("mark", "D1"), p) for p in spots], read=False)[1]
    assert not run(1, 6)
    assert run(4, 1)[("mark", "D1")]["proven"] == 4


def _facing(d, away=False):
    """Two leaves of 24" that stand off one wall, `d` inches between them."""
    a = _drawn(0.0, 24.0, gaps=[23.0])
    b = _drawn(d * PPI, 24.0, gaps=[25.0])
    if away:
        b["leaves"][0].update(a=(d * PPI, 0.0), b=(d * PPI, -24.0 * PPI))
    return [a, b]


def test_two_leaves_that_face_each_other_may_be_a_pair():
    """Their pair could not be proven: neither is a single door sure, and the pairs of their width are at least so many."""
    from lib import plan_door_leaves as dl, plan_door_ledger as pdl
    assert dl.facing_leaves(_facing(48.0), PPI) == [(0, 1)]
    assert dl.facing_leaves(_facing(48.0, away=True), PPI) == []            # (one opens to the other side)
    assert dl.facing_leaves(_facing(70.0), PPI) == [] and dl.facing_leaves(_facing(30.0), PPI) == []
    pair = dict(_drawn(900.0, 24.0), n=2, width_in=24)
    loose = [dict(o, facing=True) for o in _facing(48.0)]
    rows = _held(loose + [pair], [pdl.entry(("untagged", 2, 24), pair["box"][:2], pair["box"], words='pair of 24"')])[1]
    assert rows[("untagged", 2, 24)]["proven"] == 1 and rows[("untagged", 2, 24)]["why"], rows


def test_a_leaf_of_another_length_beside_a_marks_tag_holds_no_number():
    """Three doors of 36" with their tags, and a leaf of 17" (a cabinet's) beside one of the tags."""
    from lib import plan_door_ledger as pdl

    def run(w):
        tags = [{"text": "D4", "x": 400.0 * k + 30, "y": 30.0, "box": (400.0 * k + 20, 24.0, 400.0 * k + 40, 36.0)} for k in range(3)]
        doors = [_drawn(400.0 * k, tags=[t]) for k, t in enumerate(tags)]
        return _held(doors + [_drawn(75.0, w, gaps=[], on_layer=True)], [pdl.entry(("mark", "D4"), (t["x"], t["y"]), t["box"]) for t in tags],
                     sizes={"D4": 36.0})[1]
    assert not run(17.0)
    assert ("mark", "D4") in run(36.0)
