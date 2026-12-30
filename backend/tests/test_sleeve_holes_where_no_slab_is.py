"""A HOLE WHERE THE FLOOR HAS NO SLAB: in an elevator shaft, a stair, a chute or an opening, or past the outer walls. It is said and it stands in the engineer's
list; what belongs there (a duct in a duct shaft, a standpipe in a stair) is not named; and a floor whose shafts could not be read is said to be not checked, never
that it is fine. Made-up buildings."""
from __future__ import annotations

import random
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_electric_risers_a_person_places as Q  # noqa: E402
import test_sleeve_drawing_routes as R  # noqa: E402
import test_sleeve_duct_and_riser_holes as D  # noqa: E402
import test_sleeve_shop_drawing_places as M  # noqa: E402
from lib import plan_sleeve_engineer as E  # noqa: E402
from lib import plan_sleeve_shafts as SF  # noqa: E402
from lib import plan_sleeve_sheet as H  # noqa: E402
from lib import plan_sleeve_store as S  # noqa: E402
from lib import plan_sleeve_walls as W  # noqa: E402

fresh = R.fresh
PPI = M.PPI
THICK = 8


def ring(x0, y0, x1, y1, gap=None):
    """The four walls about a clear space (inches). `gap`: (from, to) left open in the wall below it."""
    t = THICK
    low = [[x0 - t, y1, x1 + t, y1 + t]] if not gap else [[x0 - t, y1, gap[0], y1 + t], [gap[1], y1, x1 + t, y1 + t]]
    return [[x0 - t, y0 - t, x1 + t, y0], [x0 - t, y0, x0, y1], [x1, y0, x1 + t, y1], *low]


OUTER = ring(-20, -20, 690, 330)
LIFT, STAIR, DUCTS, CHUTE = (300, 60, 390, 150), (100, 180, 180, 300), (430, 60, 450, 130), (520, 60, 545, 85)


def pages(*spaces, floors="123", outer=OUTER):
    rows = [{"page_id": f"A{f}", "payload": {"kind": "wall", "rect": [v * PPI for v in b], "axis": "h" if b[2] - b[0] > b[3] - b[1] else "v"}} for f in floors for s in spaces for b in s]
    rows += [{"page_id": f"A{f}", "payload": {"kind": "wall", "rect": [v * PPI for v in b], "axis": "h" if b[2] - b[0] > b[3] - b[1] else "v"}} for f in floors for b in outer]
    return W.of_pages(rows, ())


def name(kind, text, box):
    return {"kind": kind, "text": text, "at_pt": [(box[0] + box[2]) / 2 * PPI, (box[1] + box[3]) / 2 * PPI]}


CORE = [name("elevator", "ELEVATOR 1", LIFT), name("stair", "STAIR A", STAIR), name("shaft", "MECH SHAFT", DUCTS), name("chute", "CHUTE", CHUTE)]
WALLS = pages(ring(*LIFT, gap=(325, 367)), ring(*STAIR), ring(*DUCTS), ring(*CHUTE))


def held_with(names=CORE, rooms=(), sheets=(), plumbing=D.PIPES, structure=None, floors="123"):
    h = D.held(list(sheets), plumbing=plumbing, structure=structure, floors=floors)
    if names is not None:
        h["shafts"] = {f"A{f}": {"names": [dict(n) for n in names], "rooms": [[x * PPI, y * PPI] for x, y in rooms]} for f in floors}
    return h


def floors_of(held, *risers, walls=WALLS, floor="2"):
    """`risers`: (trade, size, (x, y) in inches)."""
    doc = Q.person(held, *((t, size, 1, "across", (x * PPI, y * PPI), floor, floor) for t, size, (x, y) in risers), floor=floor)
    return {d["floor"]["key"]: d for d in S.floors(held, S.of_set(doc, "filed"), electric=Q.NONE, walls=walls)}


def flags(d):
    return {n: t["text"] for t in d["trouble"] if t["kind"] in ("shaft", "edge") for n in map(str, t["of"])}


def middle(b):
    return ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)


# ── what a plan names ───────────────────────────────────────────────────────

def words(*lines, way="ltr"):
    """Lines of words 8 high; (x, y, "ELEVATOR #1")."""
    out = []
    for x, y, t in lines:
        for w in t.split():
            n = 6 * len(w)
            out.append((w, x, y, x + n, y + 8, way))
            x += n + 4
    return out


@pytest.mark.parametrize("lines,want", [
    ([(100, 100, "ELEVATOR #1")], [("elevator", "ELEVATOR 1")]), ([(100, 100, "PASSENGER"), (100, 110, "ELEVATOR")], [("elevator", "ELEVATOR")]), ([(100, 100, "STAIR"), (100, 111, '"B"')], [("stair", "STAIR")]),
    ([(100, 100, "MECH"), (100, 111, "SHAFT")], [("shaft", "MECH SHAFT")]), ([(100, 100, "MECH. SHAFT")], [("shaft", "MECH SHAFT")]), ([(100, 100, "TRASH CHUTE")], [("chute", "TRASH CHUTE")]), ([(100, 100, "STAIRS"), (100, 111, "68SF")], [("stair", "STAIRS")]),
    ([(100, 100, "ELEVATOR LOBBY")], []), ([(100, 100, "ELEVATOR"), (100, 111, "MACHINE ROOM")], []), ([(100, 100, "STAIR"), (100, 111, "VESTIBULE")], []), ([(100, 100, "PROVIDE FIRE STOPPING AT EACH SHAFT")], []), ([(100, 100, "ELEVATOR/GARAGE ACCESS")], []),
    ([(100, 100, "SEE STAIR DETAILS")], [])])
def test_a_name_is_told_from_a_note_and_from_the_room_beside_it(lines, want):
    assert [(n["kind"], n["text"]) for n in SF.names_of(words(*lines))] == want


def test_a_name_that_reads_upward_is_a_name():
    up = [("DUCT", 100, 180, 108, 204, "btt"), ("SHAFT", 100, 146, 108, 176, "btt")]
    got, = SF.names_of(up)
    assert (got["kind"], got["text"]) == ("shaft", "DUCT SHAFT") and got["at_pt"] == [104.0, 175.0]


# ── a hole a person adds ────────────────────────────────────────────────────

@pytest.mark.parametrize("trade", ["electric", "fire_alarm", "low_voltage", "refrigerant", "other"])
@pytest.mark.parametrize("box,said", [(LIFT, "an elevator shaft (ELEVATOR 1 on A-102)"), (STAIR, "a stair (STAIR A on A-102)"), (DUCTS, "a duct shaft (MECH SHAFT on A-102)"), (CHUTE, "a chute (CHUTE on A-102)")])
def test_what_a_person_adds_in_a_shaft_or_stair_is_kept_and_goes_to_the_engineer(trade, box, said):
    d = floors_of(held_with(), (trade, 4, middle(box)))["2"]
    r, = d["added"]
    t, = [t for t in d["trouble"] if t["kind"] == "shaft"]
    assert t["of"] == [r["no"]] and t["no"] in r["trouble"] and t["certain"] and f"inside {said}" in t["text"], t["text"]
    assert r["at_pt"] == [pytest.approx(v * PPI, abs=0.01) for v in middle(box)]          # it stays where it was put


def test_a_hole_that_cuts_the_edge_of_a_shaft_is_said_to_cut_it():
    for x, how in ((LIFT[2] - 1.5, "is inside an elevator shaft"), (LIFT[2] + 1.5, "cuts into an elevator shaft"), (LIFT[2] + 3.3, "is at the edge of an elevator shaft"), (LIFT[2] + 12, None)):      # a 6 in hole
        got = flags(floors_of(held_with(), ("electric", 4, (x, 100)))["2"])
        assert (how in got["E-1"]) if how else not got, (x, got)


def test_an_opening_the_framing_plan_leaves_counts_and_a_name_in_it_says_what_it_is():
    st = [m for f in "123" for m in M.columns(f)] + [M.member("2", "slab_opening", 560, 200, 620, 260), M.member("2", "slab_opening", *LIFT)]
    got = flags(floors_of(held_with(structure=st), ("electric", 4, (590, 230)), ("electric", 4, middle(LIFT)))["2"])
    assert "inside an opening in the slab (S-102 leaves an opening there)" in got["E-1"] and "inside an elevator shaft (ELEVATOR 1 on A-102; S-102 leaves an opening there)" in got["E-2"]


def test_an_electric_shaft_is_where_an_electric_riser_belongs():
    names = [dict(CORE[2], text="ELEC SHAFT")]
    got = flags(floors_of(held_with(names), ("electric", 4, middle(DUCTS)), ("refrigerant", 2, (440, 70)))["2"])
    assert "E-1" not in got and "a shaft (ELEC SHAFT" in got["MP-1"]


# ── past the edge ───────────────────────────────────────────────────────────

def test_a_hole_outside_the_outer_walls_is_said_with_its_distance():
    d = floors_of(held_with(), ("electric", 4, (740, 100)), ("electric", 4, (600, 250)))["2"]
    far = flags(floors_of(held_with(), ("electric", 4, (740, 100)), ("electric", 4, (720, 250)))["2"])
    assert "3'-6\" outside" in far["E-1"] and "1'-10\" outside" in far["E-2"] and far["E-1"] != far["E-2"]                          # each with a distance of its own
    assert "E-1 is 3'-6\" outside the outer walls of the floor: there may be no slab there" in flags(d)["E-1"] and "E-2" not in flags(d)


def test_a_yard_open_to_the_outside_is_outside():
    outer = [[-28, -28, 698, -20], [-28, -20, -20, 330], [690, -20, 698, 330], [-28, 330, 200, 338], [500, 330, 698, 338], [200, 160, 208, 338], [492, 160, 500, 338], [200, 152, 500, 160]]
    st = [m for f in "123" for m in M.columns(f) if m["tag"] != "C4"]
    got = flags(floors_of(held_with([], structure=st), ("electric", 4, (350, 260)), ("electric", 4, (350, 100)), walls=pages(outer=outer))["2"])
    assert "outside the outer walls" in got["E-1"] and "E-2" not in got


def test_walls_read_for_a_part_of_the_floor_do_not_say_where_it_ends():
    half = ring(-20, -20, 300, 330)
    d = floors_of(held_with(), ("electric", 4, (740, 100)), ("electric", 4, (500, 200)), walls=pages(outer=half))["2"]
    assert d["shafts"]["edge"] is None and "outside the line round the columns and walls of this floor. Where the slab ends could not be read" in flags(d)["E-1"] and "E-2" not in flags(d)
    assert any("the edge of the slab: where it ends could not be read" in t for t in d["checked"]["not_held"])
    # a room the plan names that would stand outside says the same: a front that is open wider than a door
    open_front = [b for b in OUTER if b[3] != 338] + [[-28, 330, 100, 338], [400, 330, 698, 338]]
    assert floors_of(held_with(), walls=pages(outer=open_front))["2"]["shafts"]["edge"] is None


# ── what the drawings place ─────────────────────────────────────────────────

def test_the_holes_of_the_drawings_are_held_too_and_what_belongs_there_is_not_named():
    x, y = middle(LIFT)
    pipes = [*D.PIPES, *(M.riser(f, t, "sanitary", px, py, n) for t, (px, py) in (("S-7", (x, y)), ("S-8", (140, 200)), ("S-9", middle(DUCTS)), ("S-6", (384 + 14, 100))) for f, n in (("1", '2" UP'), ("2", '2" UP&DN')))]
    duct = lambda px, py: [D.sheet("1", [D.mark(px, py, "12X8 UP", 12, 8)]), D.sheet("2", [D.mark(px, py, "12X8 DN", 12, 8)])]      # noqa: E731
    stand = [D.sheet(f, [D.mark(160, 290, f'4" STANDPIPE RISER {n}', d=4, tag="FSP-1")], trade="sprinkler") for f, n in (("1", "UP"), ("2", "UP/DN"))]
    d = floors_of(held_with(plumbing=pipes, sheets=stand + duct(*middle(DUCTS))))["2"]
    got, no = flags(d), {s["tag"]: str(s["no"]) for s in d["sleeves"]}
    assert "inside an elevator shaft" in got[no["S-7"]] and "inside a stair" in got[no["S-8"]]
    assert set(got) == {no["S-7"], no["S-8"]} and len(d["ducts"]) == 2, got              # the pipe and the duct in the duct shaft, the standpipe in the stair, the pipe in the shaft's wall
    lift = floors_of(held_with(sheets=duct(x, y)))["2"]
    assert "inside an elevator shaft" in flags(lift)[lift["ducts"][0]["no"]]


def test_a_pipe_in_an_opening_of_its_own_size_is_no_flag_and_in_one_as_large_as_a_hoistway_it_is():
    pipes = [*D.PIPES, M.riser("1", "S-7", "sanitary", 575, 215, '2" UP'), M.riser("2", "S-7", "sanitary", 575, 215, '2" UP&DN')]
    for side, want in ((24, False), (70, True)):
        st = [m for f in "123" for m in M.columns(f)] + [M.member("2", "slab_opening", 565, 205, 565 + side, 205 + side)]
        assert bool(flags(floors_of(held_with(plumbing=pipes, structure=st))["2"])) is want


def test_a_pipe_of_the_drawings_beside_a_shaft_is_not_doubted_and_one_outside_the_building_is():
    pipes = [*D.PIPES, *(M.riser("2", f"S-{i}", "sanitary", 60 + 20 * i, 100, '2" UP&DN') for i in range(3, 30)), M.riser("1", "S-70", "storm", 712, 100, '4" UP'), M.riser("2", "S-70", "storm", 712, 100, '4" UP&DN')]
    d = floors_of(held_with([], plumbing=pipes))["2"]
    out = next(str(s["no"]) for s in d["sleeves"] if s["tag"] == "S-70")
    assert set(flags(d)) == {out} and "outside the outer walls" in flags(d)[out]


# ── what was not looked at ──────────────────────────────────────────────────

def test_a_floor_whose_shafts_were_not_read_is_never_said_to_be_fine():
    for held, walls, want in ((held_with(None), WALLS, "this reading did not look for them. Read the drawings again"), (held_with([]), WALLS, "none could be read on this floor"),
                              (held_with(), {}, "the walls around the name do not close")):
        d = H.in_plain_words(floors_of(held, ("electric", 4, middle(LIFT)), walls=walls)["2"])
        lines = [t for t in H.not_held(d) if want in t]
        assert lines and all(t.startswith("NOT CHECKED against ") for t in lines), H.not_held(d)
        assert not flags(d) and "elevator" not in H.clear_words(d)[0]
        assert any(want in t for t in SF.map_of(d)["not_checked"]) and any(want in t for t in S.floor_payload(d, {})["checked"]["not_held"])


def test_what_the_holes_were_held_against_is_said_with_its_sheets():
    d = floors_of(held_with())["2"]
    assert d["checked"]["shafts"] == "The holes were held against the elevator shafts, the chute, the stairs, the duct shafts and the outer walls too (A-102)." and not any("elevator" in t for t in d["checked"]["not_held"])
    assert d["checked"]["shafts"] in H.clear_words(d)[0]


def test_a_plan_that_does_not_open_leaves_the_floor_not_checked_and_the_rest_as_it_was():
    from lib import plan_sleeve_added as A

    class Page:
        directed_word_boxes = words((100, 100, "ELEVATOR #1"), (300, 100, "ELECTRIC CLOSET"), (500, 100, "BEDROOM"))

        def close(self):
            pass
    docs = S.floors(held_with(None))

    def opens(p):
        if p["page_id"] == "A1":
            raise OSError("gone")
        return Page()
    seen = {}
    rooms = A.read_rooms(docs, opens, seen)
    assert sorted(seen) == ["A2", "A3"] == sorted(rooms) and [n["text"] for n in seen["A2"]["names"]] == ["ELEVATOR 1"] and len(seen["A2"]["rooms"]) == 1


# ── nothing else moves ──────────────────────────────────────────────────────

def test_no_number_place_or_size_changes_and_lines_only_come_in():
    pipes = [*D.PIPES, *(M.riser("2", f"S-{i}", "sanitary", 60 + 20 * i, 100, '2" UP&DN') for i in range(3, 30))]
    bare, new = floors_of(held_with(None, plumbing=pipes), walls=None), floors_of(held_with(plumbing=pipes))
    for f in bare:
        a, b = bare[f], new[f]
        assert Q.others(a) == Q.others(b)
        assert [(t["of"], t["text"]) for t in a["trouble"]] == [(t["of"], t["text"]) for t in b["trouble"] if t["kind"] not in ("shaft", "edge")]
    assert flags(new["2"])


def test_every_place_is_told_as_the_plain_geometry_has_it():
    rnd, held = random.Random(7), held_with()
    spots = [(rnd.uniform(-15, 685), rnd.uniform(-15, 325)) for _ in range(120)] + [(x + dx, y + dy) for b in (LIFT, STAIR, DUCTS, CHUTE) for x in (b[0], b[2]) for y in (b[1], b[3]) for dx in (-9, 0, 9) for dy in (-9, 0, 9)]
    d = floors_of(held)["2"]
    for x, y in spots:
        h = E._Hole("E-1", (x * PPI, y * PPI), 3.0, True, 0.5, {"basis": "person", "trade": "electric"})
        got = [t for t in SF.holds(h, d) if t["of"] == "area"]
        best = []
        for b in (LIFT, STAIR, DUCTS, CHUTE):
            inside = b[0] < x < b[2] and b[1] < y < b[3]
            off = min(abs(x - b[0]), abs(x - b[2]), abs(y - b[1]), abs(y - b[3])) if inside else np.hypot(max(b[0] - x, 0, x - b[2]), max(b[1] - y, 0, y - b[3]))
            gap = (-off if inside else off) - 3.0
            if gap < 0.3:
                best.append("in" if inside and off > 0.7 else "cuts" if gap < -0.7 else "at?")
        assert not best and not got or len(got) == 1 and (got[0]["how"] in best or "at?" in best) or best == ["at?"], (x, y, got, best)


def test_the_picture_to_tap_leaves_the_marks_to_the_screen_which_gets_each_with_its_colour():
    d = floors_of(held_with(), ("electric", 4, middle(LIFT)))["2"]
    page, _corner = H.place_page(d, {})
    assert "already" not in " ".join(str(o) for o in vars(page).values())
    m = SF.map_of(d)
    assert {x["no"] for x in m["marks"]} == {str(h.no) for h in E.holes(d)} and all(len(x["colour"]) == 7 and x["trade"] for x in m["marks"])
    assert [x["id"] for x in m["marks"] if x["no"] == "E-1"] == [d["added"][0]["id"]] and m["limits"] == {"between": E.BETWEEN_IN, "column": 36.0}
    assert m["tol"] == d["added"][0]["tolerance_in"] and m["hole"]["by_size"]["4"] == d["added"][0]["hole"]["d_in"]
