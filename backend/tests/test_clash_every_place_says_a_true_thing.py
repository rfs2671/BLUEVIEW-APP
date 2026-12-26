"""What the clash list says of a place is what the drawings show there: one line a place, its concrete and its pipes named, its picture explained, and
nothing lost without a word. Every building here is made up; nothing reads a drawing."""
from __future__ import annotations

import os
import re
import sys
import types

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from lib import plan_align as AL  # noqa: E402
from lib import plan_clash as C  # noqa: E402
from lib import plan_clash_concrete as X  # noqa: E402
from lib import plan_clash_list as L  # noqa: E402
from lib import plan_clash_pages as P  # noqa: E402
from lib import plan_clash_rooms as R  # noqa: E402
from lib import plan_clash_symbols as Z  # noqa: E402
from lib import plan_member_fit as MF  # noqa: E402
from lib import plan_member_ledger as ML  # noqa: E402
from lib import plan_sleeves as SL  # noqa: E402
from lib import plan_stacks as PS  # noqa: E402
from lib import plan_structural as ST  # noqa: E402
from lib import plan_structural_concrete as SC  # noqa: E402
from lib import plan_structure_vs_arch as V  # noqa: E402
from tests import test_structure_vs_architect as T  # noqa: E402
from tests import test_vents_and_drains_without_a_tag_are_read as D  # noqa: E402

SQ = lambda x, y, w, h: [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]      # noqa: E731


# ── room names ───────────────────────────────────────────────────────────────

def _labels(*words):
    boxes = [(t, x - 3.0 * len(t), y - 4.0, x + 3.0 * len(t), y + 4.0, "ltr") for t, x, y in words]
    page = types.SimpleNamespace(words=[(t, x, y) for t, x, y in words], directed_word_boxes=boxes, close=lambda: None)
    return [l["text"] for l in SL.sheet_labels([("t", [{"page_id": "a"}])], lambda _p: page, ["a"])["a"]]


@pytest.mark.parametrize("name", ["HALLWAY", "PASSAGE", "PASSAGEWAY", "BATH"])
def test_the_name_of_a_way_or_a_bath_is_a_room(name):
    assert _labels((name, 100, 100)) == [name]


def test_water_sprinkler_and_egress_name_a_room_only_with_the_word_that_makes_them_one():
    assert "WATER METER" in _labels(("WATER", 100, 100), ("METER", 140, 100))
    assert _labels(("SPRINKLER", 100, 100), ("ROOM", 150, 100)) == ["SPRINKLER ROOM"]
    assert _labels(("SPRINKLER", 100, 100), ("ROOM", 100, 111)) == ["SPRINKLER ROOM"]
    assert _labels(("WATER", 100, 100)) == _labels(("SPRINKLER", 100, 100), ("HEAD", 150, 100)) == _labels(("EGRESS", 100, 100)) == []


def test_a_note_beside_a_room_name_is_not_taken_into_the_name():
    assert _labels(("LIVING", 100, 100), ("RM", 135, 100), ("KITCHEN", 180, 100))[0] == "LIVING KITCHEN" and _labels(("REFUSE", 100, 100), ("RM", 140, 100)) == ["REFUSE"]
    assert _labels(("WATER", 100, 100), ("RM", 140, 100)) == ["WATER ROOM"]
    assert _labels(("KITCHEN", 100, 100), ("PEEP", 150, 100), ("HOLE", 185, 100)) == ["KITCHEN"]


# ── one line a place ─────────────────────────────────────────────────────────

def _open(floors=("2",), at=((500.0, 500.0),), status="within_tolerance", rank=0):
    n = len(at)
    return {"id": "open", "kind": "pipes_in_open_floor", "track": "t", "floors": list(floors), "status": status, "rank": rank, "title": f"{n} pipe{'s' * (n > 1)} drawn in the open",
            "place": "Lower middle of sheet P-2. Floor 2.", "story": ["P-2 draws this pipe on the open floor, with no wall or shaft found around it.", "The note reads DN: the pipe goes down through this floor."],
            "note": "P-2 draws this pipe on the open floor, with no wall or shaft found around it.", "detail": [], "sheets": ["P-2"],
            "crop": {"page_id": "p", "box": [0, 0, 900, 900], "marks": [[x + 40, y + 30, 4.5] for x, y in at]}, "at_arch": [["a", x, y, 3.0] for x, y in at]}


def _beside(floors=("1", "2"), at=((500.0, 500.0),), status="within_tolerance"):
    return {"id": "beside", "kind": "vertical_in_concrete_wall", "track": "t", "floors": list(floors), "status": status, "rank": 1, "title": "A drain pipe drawn close beside a concrete wall",
            "place": "Elevator wall, by Corridor. Floors 1 and 2.", "story": ["The middle of the pipe is drawn 2.5 in from the concrete and its size could not be read."], "note": "n", "detail": [], "sheets": ["A-2"],
            "crop": {"page_id": "a", "box": [300, 300, 700, 700], "member": SQ(400, 505, 200, 12), "marks": [[x, y, 3.0] for x, y in at]}}


def test_a_pipe_beside_a_wall_is_one_line_and_never_said_to_have_no_wall():
    out = L.join_same_place([_open(), _beside()])
    assert [i["id"] for i in out] == ["beside"]
    text = " ".join(out[0]["story"]) + out[0]["note"]
    assert "no wall or shaft found" not in text and "close to a concrete wall" in text
    assert "goes down through this floor" in " ".join(out[0]["story"]) and "P-2" in out[0]["sheets"] and out[0]["joined"] == ["open"]


def test_a_more_serious_line_or_one_with_other_pipes_keeps_its_place_and_the_two_point_at_each_other():
    for a in (_open(status="flag"), _open(at=((500.0, 500.0), (560.0, 420.0))), _open(floors=("2", "3"))):
        out = {i["id"]: i for i in L.join_same_place([a, _beside()])}
        assert set(out) == {"open", "beside"}
        assert "no wall or shaft found" not in " ".join(out["open"]["story"]) and "2.5 in from the concrete" in out["open"]["note"]
        assert "same pipe on the open floor" in out["beside"]["note"]


def test_a_pipe_at_no_concrete_keeps_its_words():
    a = _open(at=((100.0, 100.0),))
    assert L.join_same_place([a, _beside()])[0]["story"] == a["story"]


def _differ(ident, element, members, title, floors=("1",), status="plan_difference", **kw):
    return dict({"id": ident, "kind": "structure_vs_architect", "element": element, "track": "t", "floors": list(floors), "status": status, "rank": 1, "title": title, "place": f"{ident}. Floor 1.",
                 "story": [f"{title} by this much."], "note": "", "detail": [], "sheets": ["S-1"], "crop": {"page_id": "a", "box": [0, 0, 900, 900], "members": members, "marks": []}}, **kw)


def test_a_core_wall_with_doors_in_it_and_another_thickness_is_one_line():
    core = _differ("core", "shear_wall_core", [SQ(100, 100, 200, 12), SQ(100, 112, 12, 90)], "Doors drawn through solid concrete walls", status="flag")
    wall, other = _differ("wall", "wall", [SQ(100, 100, 200, 12)], "Concrete wall drawn another thickness"), _differ("far", "wall", [SQ(600, 100, 200, 12)], "Concrete wall drawn another thickness")
    out = {i["id"]: i for i in L.join_same_place([core, wall, other])}
    assert set(out) == {"core", "far"} and "another thickness by this much" in " ".join(out["core"]["story"])
    out = L.join_same_place([core, dict(wall, floors=["1", "2"])])
    assert len(out) == 2                                                    # a floor the first line does not name is not hidden in it


def test_a_column_that_narrows_a_corridor_and_is_drawn_bigger_is_one_line():
    col = SQ(100, 100, 24, 24)
    narrow = {"id": "narrow", "kind": "exit_width", "track": "t", "floors": ["1"], "status": "flag", "rank": 0, "title": "A column narrows the corridor to about 2 ft 4 in", "place": "In the corridor. Floor 1.",
              "story": ["a", "b"], "note": "", "detail": [], "sheets": ["P-1"], "crop": {"page_id": "p", "box": [0, 0, 900, 900], "member": SQ(140, 150, 24, 24), "marks": []}, "member_at": ["a", col]}
    out = L.join_same_place([narrow, _differ("big", "column", [col], "Column drawn bigger than the architect shows")])
    assert [i["id"] for i in out] == ["narrow"] and "drawn bigger" in " ".join(out[0]["story"])
    door = dict(_differ("door", "column", [col], "Column drawn bigger than the architect shows, at exit door E1"), story=["It is drawn 24x24.", "The bigger column would stand about 5 inches into the exit door E1 opening."])
    assert "5 inches into the exit door" in " ".join(L.join_same_place([narrow, door])[0]["story"])
    parking = _differ("cars", "parking", [col], "Parking: bigger columns take room from 5 spaces")
    assert len(L.join_same_place([narrow, parking])) == 2


# ── what the note of a neighbour does not say ────────────────────────────────

def test_the_note_of_a_neighbour_in_a_wall_is_not_the_note_of_the_pipe_in_the_open():
    row = lambda tag, note, x: {"tag_id": tag, "note": note, "notes": [note], "_xy": (x, 100.0), "stack_radius_pt": 3.0, "arch_page_id": "a", "at_arch": [x, 100.0]}      # noqa: E731
    mine, his = row("W-1", "UP", 100.0), row("S-9", "DN", 130.0)
    g = {"kind": "room", "rows": [mine, his], "open_rows": [mine], "centre": (100.0, 100.0), "clear_in": 9.0, "names": ["BEDROOM"]}
    it = R.pipe_item([{"g": g, "sheet": {"page": {"page_id": "p", "sheet_number": "P-2"}, "floors": ["2"], "size": (900, 900)}}], "t")
    assert "S-9" not in it["note"] and "S-9" not in str(it.get("tag"))


# ── circles nobody could read ────────────────────────────────────────────────

def _circle(x, y, r=2.25):
    return {"x": x, "y": y, "r": r, "why": "drawn with another pen", "at_arch": [x, y]}


def test_a_circle_drawn_with_another_pen_inside_a_column_is_a_place():
    col = D._column(980, 780, 40, 40)
    items, _l = D._run(D._row(other_at=[_circle(1000, 800), _circle(1300, 800)], other_round=2), structure=[col])
    assert [(i["status"], i["rank"], len(i["crop"]["marks"])) for i in items] == [("within_tolerance", 1, 1)]
    assert "may be a pipe" in items[0]["title"] and "could not read" in items[0]["story"][0]


def test_an_unread_circle_of_a_pipes_size_inside_a_column_is_a_place_and_a_wide_one_is_not():
    col = D._column(980, 780, 40, 40)
    assert len(D._run(D._row(unread=[_circle(1000, 800)]), structure=[col])[0]) == 1
    assert D._run(D._row(unread=[_circle(1000, 800, 14 * D.PPI)]), structure=[col])[0] == []
    assert D._run(D._row(unread=[_circle(1000, 800)]), structure=[col], lined=False)[0][0]["status"] == "within_tolerance"


def test_the_place_of_a_circle_with_another_pen_is_kept():
    d, _c = D._tagged()
    d += [D._pipe(1000, 800, r=1.4), D._pipe(1100, 800, pen=0.5)]
    f, = D._read(D.Page(d))
    assert sorted(round(o["x"]) for o in f["other_at"]) == [1000, 1100] and f["other_round"] == 2


# ── a small overlap and a missing hole ───────────────────────────────────────

def test_a_vent_with_no_hole_close_to_a_wall_is_the_engineers_for_the_hole_only():
    vents = [D._symbol("vent through the roof", 600 + 200 * i, 800, "vent", "VTR") for i in range(3)]
    col = D._column(1000.4, 780, 40, 40)
    items, _l = D._run(D._row(vents), [D._hole("vent", 600, 800), D._hole("vent", 800, 800)], structure=[col])
    it = next(i for i in items if i["rank"] == 1)
    if "smaller than the drawings can prove" in it["note"]:
        assert "no hole for it" in it["title"] and it["story"][1].startswith("The sleeve plan shows no hole for it: ") and "overlap with the concrete is smaller" in it["story"][1]
    else:
        pytest.fail("the overlap is meant to be a hair: " + str(it["story"]))


# ── the printed column number ────────────────────────────────────────────────

def test_a_place_is_found_by_the_nearest_printed_column_number():
    from lib import plan_clash_marks as MK
    cols = [{"element": "column", "tag": t, "track": "t", "a_sheet": {"page_id": "a"}, "polygon_a": SQ(x, 100, 24, 24)} for t, x in (("14", 100), ("15", 500))]
    row = {"record_type": "clash_more_item", "track": "t", "floors": ["2"], "floors_text": "floor 2", "title": "1 pipe drawn in the open", "place": "Middle of sheet P-2, where the app could not tell the room. Floor 2.",
           "crop": {"page_id": "p", "marks": [[9, 9, 3]]}, "at_arch": [["a", 124 + 60, 112, 3.0]]}
    flag = {"concrete": True, "track": "t", "a_sheet": {"page_id": "a"}, "frame": {"element": "column", "polygon_a": SQ(500, 100, 24, 24)}, "entries": [{"x": 512, "y": 112}]}
    MK.locate({"flags": [flag]}, [row], MK.Columns(cols, {"a": 1.0}))
    assert row["place"] == "Middle of sheet P-2, where the app could not tell the room, about 5 ft from column 14. Floor 2."
    assert X._by_number("Column, by the stair", flag["near_column"]) == "Column 15, by the stair"
    far = dict(row, place="Middle of sheet P-2. Floor 2.", at_arch=[["a", 2000, 112, 3.0]])
    MK.locate({}, [far], MK.Columns(cols, {"a": 1.0}))
    assert far["place"] == "Middle of sheet P-2. Floor 2."


# ── the picture ──────────────────────────────────────────────────────────────

def test_every_colour_of_a_picture_is_named():
    box = {"page_id": "a", "box": [0, 0, 900, 900]}
    k = X.picture_key({"kind": "vertical_in_concrete_wall", "title": "A drain pipe drawn inside a concrete wall", "crop": dict(box, member=SQ(10, 10, 200, 12), tint=[SQ(400, 10, 20, 20)], marks=[[100, 15, 3]])})
    assert "Red outline: the concrete wall" in k and "Light red: concrete of the structural plan" in k and "Orange" not in k and "Pink ring: the pipe" in k
    k = X.picture_key({"kind": "exit_width", "title": "A column narrows the corridor", "crop": dict(box, member=SQ(10, 10, 24, 24), runs=[[[34, 20], [90, 20]]])})
    assert "Blue line: the clear width" in k and "concrete column" in k
    assert "Pink ring: the circle" in X.picture_key({"kind": "place", "title": "1 circle that may be a pipe, drawn inside a concrete column", "crop": dict(box, marks=[[100, 15, 3]])})
    three = {"kind": "pipes_in_open_floor", "title": "3 pipes drawn in the open", "crop": dict(box, marks=[[100, 15, 3], [100, 25, 3]])}
    assert X.picture_key(three) == "Pink rings: the pipes that this drawing shows (2 of 3)."      # the third is on the other plumbing sheet
    k = X.picture_key({"what": "Shaded area", "crop": dict(box, tint=[SQ(10, 10, 20, 20)], marks=[[15, 15, 3]])})
    assert "could not read" in k and "Pink rings" in k
    own = "The structural plan S-1 draws the red outline; the architect's plan A-1 draws the concrete tinted orange."
    assert X.picture_key({"kind": "structure_vs_architect", "title": "x", "detail": [{"label": "In the picture", "value": own}], "crop": dict(box, members=[SQ(10, 10, 200, 200)])}) == own


# ── what is quoted, and what is named ────────────────────────────────────────

def _notes(text):
    return V.find_opening_notes([], None, [{"sheet_number": "RCP-1", "notes": f"5. {text}"}])


def test_a_page_of_rules_is_not_quoted_only_its_sentence_about_openings_is():
    filler = "ALL LIGHTS ARE CENTERED IN THE ROOM UNLESS NOTED BY THE ARCHITECT. " * 12
    assert _notes(filler + "FILL ALL SLAB OPENINGS AS APPROVED BY THE STRUCTURAL ENGINEER.") == []
    (n,) = _notes(filler + "NO OPENING IS MADE IN A WALL WITHOUT THE APPROVAL OF THE ENGINEER. " + filler)
    assert n["text"] == "NO OPENING IS MADE IN A WALL WITHOUT THE APPROVAL OF THE ENGINEER."
    assert _notes("NO OPENINGS WITHOUT THE WRITTEN APPROVAL OF THE ENGINEER.")[0]["text"].startswith("NO OPENINGS")


def test_no_apartment_is_named_from_a_distance():
    arch = {"apartments": [{"name": "9Z", "x0": 90, "x1": 110, "y0": 90, "y1": 110}], "rooms": []}
    assert V.place_of(arch, (120.0, 120.0), []) == V.PLACE_NONE


def test_the_depth_of_a_circles_middle_is_called_that():
    m = lambda **e: [{"floor": "2", "status": "flag", "residual_in": 1.0, "_geo": {"measures": [dict({"what": "riser"}, **e)]}}]      # noqa: E731
    assert X.engineer_numbers(m(centre_depth_in=2.9), "column") == "The middle of the pipe is drawn 2.9 in inside the column; the two drawings line up within 1.0 in."
    two = m(centre_depth_in=2.9) + [dict(m(centre_depth_in=2.9)[0], floor="3")]
    assert "middle of the pipe is" in X.engineer_numbers(two, "wall")                # one pipe on two floors is one pipe
    assert X.engineer_numbers(m(overlap_in=2.9), "column").startswith("Up to 2.9 in into the column")


# ── plain words ──────────────────────────────────────────────────────────────

def test_no_name_of_the_program_reaches_the_reader():
    w = P.plain_reason("no architectural plan that could be used is titled ELEVATOR_BULKHEAD")
    assert "_" not in w and "the elevator bulkhead" in w
    line = P.refusal_line({"what": "plan", "label": "A-7.00", "reason": "the plan's scale could not be read, so no distance in inches can be stated: not checked"})
    assert line.startswith("Plan A-7 ") and "not checked" not in line
    assert [C._level_words(v) for v in ("FLOOR_1", "FLOORS_1_AND_2", "FLOORS_2_TO_4", "ROOF", None)] == ["Floor 1", "Floors 1 and 2", "Floors 2 to 4", "Roof", None]


def test_the_count_of_pipes_floor_by_floor_is_said_once():
    base = [{"floor": str(f), "_geo": {"n": 1 if f in (4, 5, 6) else 2}} for f in range(4, 11)]
    assert X._pipe_count_words(base)[0] == "2 pipes (only 1 on floors 4 to 6)"
    assert X.pipes_title_words(["storm"]) == "Storm pipes" and X.pipes_title_words(["other"]) == "Pipes"


# ── every drawing is read ────────────────────────────────────────────────────

@pytest.mark.parametrize("layer, system", [("P-SANR-PIPE", "sanitary"), ("P-SANR-VENT", "vent"), ("P-DOMW-CPIP", "cold water"), ("P-DOMW-HPIP", "hot water"), ("P-DOMW-RPIP", "hot water return"),
                                           ("P-PIPE-SSWR", "sanitary")])
def test_the_national_standards_plumbing_layers_carry_pipes(layer, system):
    assert PS.PIPE_LAYER.search(layer) and next(s for rx, s in PS._LAYER_SYSTEM if rx.search(layer)) == system
    assert not PS.PIPE_LAYER.search("P-ANNO-PIPE") and not PS.PIPE_LAYER.search("P-SANR-FIXT")


def test_one_sleeve_drawing_titled_for_several_floors_is_read_for_each_of_them(monkeypatch):
    monkeypatch.setattr(SL, "is_sleeve_sheet", lambda *a: (True, ""))
    page = types.SimpleNamespace(words=[], drawings=[], directed_word_boxes=[], close=lambda: None)
    out = SL.read_sleeve_sheets([("t", [{"page_id": "s", "sheet_number": "SL-1", "sheet_title": "2ND THRU 6TH FLOOR SLEEVES", "page_number": 1}])], lambda _p: page)
    assert sorted(str(r.get("floor")) for r in out["sheets"]) == ["2", "3", "4", "5", "6"]


def test_a_place_the_walls_hold_is_not_refused_for_columns_the_plan_leaves_out(monkeypatch):
    def confirm(arch, other, dx, dy, ppi, share, floors=False):
        return (AL.CONTRADICTED, "the columns stand on nothing: " + "nothing here says which", {"gain": 1.0, "more_in": 0.0, "worst_in": 0.0}) if share != 1.0 else (AL.UNCONFIRMED, "", {"gain": 1.0, "more_in": 0.0, "worst_in": 0.0})
    monkeypatch.setattr(AL, "confirm", confirm)
    sheet = {"segs": [(0, 0, 1, 1)], "pt_per_in": 1.5, "number": "X"}
    old = {"usable": True, "dx": 1.0, "dy": 2.0, "rotation": 0, "anchor_fraction": 0.1, "max_in": 1.0}
    assert AL.rechecked(dict(old, walls_here=0.74, walls_there=0.01), sheet, sheet)["usable"]
    assert not AL.rechecked(dict(old, walls_here=0.40, walls_there=0.01), sheet, sheet)["usable"]
    assert not AL.rechecked(dict(old, walls_here=0.74, walls_there=0.50), sheet, sheet)["usable"]


def _strip(layer=True, dots=True, tiny=True):
    ppi = 1.5
    e = {"polygon": [(0.0, 0.0), (600.0, 0.0), (600.0, 18.0), (0.0, 18.0)], "evidence": {"layer": "S-CONC-WALL"} if layer else {}}
    column = {"element": "column", "polygon": [(250.0, 0.0), (286.0, 0.0), (286.0, 18.0), (250.0, 18.0)]}
    pts = np.array([(x, 4.0 + (x * 7) % 11) for x in np.arange(3.0, 600.0, 6.0)])
    none = np.zeros((0, 2))
    ink = {"speckle": none, "hatch": np.zeros((0, 4)), "tiny": pts if dots and tiny else none}
    return SC._strip_walls([e], [column], ink, ppi)


def test_a_wall_with_a_column_in_it_is_read_from_dots_of_any_pen_on_a_concrete_layer():
    assert [r["element"] for r in _strip()] == ["shear_wall", "shear_wall"]
    assert _strip(dots=False) == []                                         # a strip with no texture is a beam between columns
    assert _strip(layer=False) == []


# ── the structural plan against the architect's ──────────────────────────────

def test_a_bigger_column_in_a_wall_is_told_by_the_faces_that_show():
    """The architect casts a 16 in deep column into a 60 in wall where the structural plan draws 12: his far face shows."""
    x0, y0 = 400.0, 600.0
    pts = [(x0, y0 - 30 * T.PPI), (x0 + 60 * T.PPI, y0 - 30 * T.PPI), (x0 + 60 * T.PPI, y0 - 18 * T.PPI), (x0 + 12 * T.PPI, y0 - 18 * T.PPI), (x0 + 12 * T.PPI, y0 + 28 * T.PPI), (x0, y0 + 28 * T.PPI)]
    d, w = T.legend()
    out = T.run(T.four(), T.Page(d + [T.body(400 + 60 * i, 600, 12, 24) for i in range(1, 4)] + [T.poly_shape(pts, T.CONC)], w))
    said = " ".join(i.get("sentence") or "" for i in out["items"]) + " ".join(n["sentence"] for n in out["minor"])
    assert re.search(r"about 4 inches", said), (out["items"], out["minor"])


@pytest.mark.parametrize("walls", [[SQ(28, -180, 10, 400)], [SQ(28, -200, 10, 218), SQ(-300, 8, 338, 10)]])
def test_a_column_cast_into_a_wall_is_not_moved_by_the_far_face_of_that_wall(walls):
    """Its near end shows on too little of its width to be believed there; the far face of the wall 2 in past its other end is no end of the column."""
    col, k = SQ(0, 0, 36, 18), T.PPI
    note = SQ(-6, 0, 6, 11)                                                # something drawn against its near end hides most of that end
    at = lambda q: [(x * k, y * k) for x, y in q]                          # noqa: E731
    U = MF.solid([at(q) for q in [col, note, *walls]], k)
    got = MF.fit((18 * k, 9 * k), 0.0, 36.0, 18.0, U, k, 1.5, 24.0)
    assert got is None or got["off_in"] < 1.0, got


def test_an_outline_the_architect_does_not_draw_is_said_so():
    rows = [T.col_row("FLOOR_1", 400, 600, 12, 24), T.col_row("FLOOR_1", 700, 600, 12, 24)]
    drawn = [T.shape(400, 600, 400 + 12 * T.PPI, 600 + 24 * T.PPI, (255, 255, 255), filled=False)]
    assert V._no_outline_there(drawn, rows, T.PPI) == [rows[1]]


def test_a_corner_column_only_the_architect_draws_is_listed_though_it_stands_outside():
    cols = [T.col_row("FLOOR_1", 400 + 240 * i * T.PPI, 600 + 240 * j * T.PPI, 12, 24) for i in range(3) for j in range(2)]
    d, w = T.legend()
    fills = [T.body(400 + 240 * i * T.PPI, 600 + 240 * j * T.PPI, 12, 24) for i in range(4) for j in range(2)]
    out = T.run(cols, T.Page(d + fills, w))
    assert [e for e in out["ledger"] if e["state"] == "only architect"], [e["state"] for e in out["ledger"]]


def test_alike_says_how_small_a_difference_is_not_seen():
    out = T.run(T.four(), T.page_for(T.body(400, 600, 12, 24)))
    assert re.search(r"Alike means to within .* is not seen$", X.plan_ledger(out, "t")[-1]["line"])


def test_a_side_that_runs_into_other_concrete_is_counted_as_not_shown():
    d, w = T.legend()
    joined = T.poly_shape([(400, 600), (400 + 90 * T.PPI, 600), (400 + 90 * T.PPI, 600 + 24 * T.PPI), (400, 600 + 24 * T.PPI)], T.CONC)      # his concrete goes on to the right of the 12 in column
    top = T.poly_shape([(400, 590), (400 + 90 * T.PPI, 590), (400 + 90 * T.PPI, 600), (400, 600)], T.CONC)
    for extra in ([joined], [T.body(400, 600, 12, 24)]):
        out = T.run(T.four(), T.Page(d + [T.body(400 + 160 * i, 600, 12, 24) for i in range(1, 4)] + extra, w))
        n = sum(1 for e in out["ledger"] if e["state"] == "same" and e.get("side_hidden"))
        assert ("runs into other concrete" in X.plan_ledger(out, "t")[-1]["line"]) == bool(n)
    es = [{"element": "column", "state": "same", "side_hidden": k < 2} for k in range(5)]
    assert ML.words(es) == "5 columns, counted on each floor: 5 drawn alike on both plans (2 of them with a side that runs into other concrete, so that side was not measured)"


def test_columns_that_stand_to_the_inch_settle_a_doubt_of_one_long_wall():
    posts = [((100.0 * i, 200.0 * (i % 2)), 0, 12.0, 24.0) for i in range(8)]
    assert ST._columns_rule_out(posts, posts, (6.0, 0.0))
    assert not ST._columns_rule_out(posts[:4], posts[:4], (6.0, 0.0))


# ── the first lines ──────────────────────────────────────────────────────────

def test_the_biggest_difference_stands_first():
    row = lambda n, off: {"id": n, "status": C.STATUS_DIFF, "rank": 1, "floors": ["3"], "sort": "moved", "off_in": off, "title": n}      # noqa: E731
    assert [i["id"] for i in sorted([row("a", 2.0), row("b", 10.0), row("c", 5.0)], key=C._item_order)] == ["b", "c", "a"]


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))


# ── a wall the architect draws dotted, and one he does not draw ──────────────

def _mark(x, y):
    return T.shape(x - 0.2, y - 0.2, x + 0.2, y + 0.2, (0, 0, 0), filled=False)


def _dots(x0, y0, w_in, h_in, each=0.25):
    """Sand and stone: `each` marks to a square inch, lying anyhow."""
    at = np.random.default_rng(7).random((int(w_in * h_in * each), 2))
    return [_mark(x0 + a * w_in * T.PPI, y0 + b * h_in * T.PPI) for a, b in at]


def _filling(x0, y0, w_in, h_in):
    """The filling of a light wall: small marks at one and the same step."""
    return [_mark(x0 + (0.5 + 2 * i) * T.PPI, y0 + (0.5 + 2 * k) * T.PPI) for i in range(int(w_in / 2)) for k in range(int(h_in / 2))]


def _wall_there(*extra, w_in=12):
    wall = T.wall_row("FLOOR_1", 400, 700, w_in, 120)
    page = T.page_for(T.body(400, 600, 12, 24))
    page.drawings = page.drawings + [d for x in extra for d in (x if isinstance(x, list) else [x])]
    led = {}
    out = V.check({"rows": T.four() + [wall], "summary": {"pairs": [{"level": "FLOOR_1", "registration": {"rms_in": 0.4, "max_in": 1.0}}]}}, lambda ref: page)
    e = [x for x in out["ledger"] if x["element"] == "wall"]
    assert len(e) == 1
    return out, e[0]


@pytest.mark.parametrize("w_in", [7, 8, 9])
def test_a_dotted_wall_that_ends_inside_the_structural_one_is_a_measured_difference(w_in):
    out, e = _wall_there(_dots(400, 700, w_in, 120))
    assert e["state"] == ML.SIZE and abs(e["arch_in"][0] - w_in) <= 1
    (v,) = [v for v in X.plan_difference_views(out, "t") if v["element"] in ("wall", "shear_wall_core")]
    said = " ".join(v["story"])
    assert "12 in thick" in said and f"about {e['arch_in'][0]} in" in said and "draws none" not in said and "no concrete" not in v["note"]


def test_a_wall_the_architect_draws_dotted_is_never_said_to_be_missing():
    out, e = _wall_there(_dots(400, 700, 12, 120))
    assert e["state"] == ML.UNTOLD and "dotted" in e["reason"]
    assert not [i for i in out["items"] if i["element"] in ("wall", "shear_wall_core")]


def test_a_wall_he_draws_half_in_his_fill_and_half_dotted_is_not_missing_a_half():
    out, e = _wall_there(T.body(400, 700, 12, 60), _dots(400, 700 + 60 * T.PPI, 12, 60))
    assert e["state"] != ML.SIZE and "no concrete" not in e["reason"]
    assert not [i for i in out["items"] if i["element"] in ("wall", "shear_wall_core")]


@pytest.mark.parametrize("extra", [[], _dots(400, 700, 1, 120), _dots(400, 700, 12, 40), _dots(400, 700, 12, 120, each=0.01), _filling(400, 700, 12, 120), _filling(400, 700, 6, 120)],
                         ids=["nothing there", "a dotted line", "dots over a third of it", "a few marks", "the filling of a light wall", "a thinner light wall"])
def test_a_wall_he_does_not_draw_is_still_a_difference(extra):
    out, e = _wall_there(extra)
    assert e["state"] == ML.NONE
    assert [i for i in out["items"] if i["element"] in ("wall", "shear_wall_core")]


def test_marks_in_an_end_shorter_than_the_wall_is_thick_prove_no_concrete_there():
    out, e = _wall_there(T.body(400, 700, 12, 112), _dots(400, 700 + 112 * T.PPI, 12, 8, each=0.5))
    assert e["state"] == ML.SIZE and "about 8 in" in e["reason"]


def test_concrete_he_leaves_out_is_said_with_its_length():
    out, e = _wall_there(T.body(400, 700, 12, 60))
    core = [i for i in out["items"] if i["element"] == "shear_wall_core"]
    assert core and core[0]["stretches"][0]["long_in"] == pytest.approx(60, abs=3)
    v = next(v for v in X.plan_difference_views(out, "t") if v["element"] == "shear_wall_core")
    assert re.search(r"over about (4 ft 1\d|5 ft [0-3]) in", v["story"][0]) and v["place"].startswith("Concrete wall") and "S-200" in X.picture_key(v)


def test_a_pipe_in_a_wall_drawn_dotted_is_not_told_that_only_one_plan_draws_the_wall():
    out, e = _wall_there(_dots(400, 700, 12, 120))
    where = X.plans_differ(out["ledger"])
    hit = X.differs_here(where, "A14", "1", [e["polygon_a"]], T.PPI)
    assert hit and "dotted" in X.differ_words(hit) and "Only" not in X.differ_words(hit)


def test_a_tag_read_at_one_pipe_is_not_given_to_the_pipe_beside_it():
    rows = [{"tag_id": t, "note": "UP", "notes": ["UP"], "_xy": (100.0, y), "stack_radius_pt": 3.0, "arch_page_id": "a", "at_arch": [100.0, y]} for t, y in (("S-1", 100.0), (None, 111.0))]
    g = {"kind": "room", "open_rows": rows, "rows": rows, "names": [], "room": None, "centre": (100.0, 105.0), "clear_in": 9.0, "floor": None}
    said = lambda g_: " ".join(R.pipe_item([{"g": g_, "sheet": {"page": {"page_id": "p", "sheet_number": "P-2"}, "floors": ["2"], "size": (900, 900)}}], "t")["story"])      # noqa: E731
    assert "(S-1, and a tag that could not be read)" in said(g)
    assert "(S-1)" in said(dict(g, open_rows=rows[:1], rows=rows[:1]))
