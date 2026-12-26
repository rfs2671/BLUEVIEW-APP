"""A part of a sheet, a wall or a column agrees with the architect's plan only where the same drawing moved, or in a mirror, would not. A
bath 8 to 24 in off or in the other hand is named with its distance; a room alike in a mirror is a move, not a mirror; what would lie as
well elsewhere is of no known place, neither right nor wrong. Two loose lines are no wall, a wall slid along itself is told by its ends,
and a column in no column of the plan is named. All drawings here are invented, their truth known."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib import plan_clash as C, plan_clash_parts as CP, plan_parts as PARTS, plan_shift, plan_structural as ST  # noqa: E402
from tests import invented_plans as I  # noqa: E402

SEEDS = [201, 203, 205]


def bath(x, y, w=92.0, h=64.0):
    """A bath along a party wall: its walls, and a tub, a basin and a closet that are alike in no mirror."""
    walls = [(x, y, x + w, y + 5), (x, y + 5, x + 5, y + h), (x + 5, y + h - 5, x + w - 34, y + h), (x + w, y, x + w + 5, y + h)]
    lines = (I.rect((x + 6, y + 6, x + 36, y + 58)) + I.rect((x + 9, y + 9, x + 33, y + 55)) + I.rect((x + 42, y + 6, x + 62, y + 24))
             + I.rect((x + 45, y + 9, x + 59, y + 21)) + I.rect((x + 68, y + 6, x + 88, y + 14)) + I.rect((x + 70, y + 14, x + 86, y + 34)))
    return walls, lines


def floor(seed, at=None):
    """A tower's floor with a bath in the largest flat's corner: (plan without it, where the bath is)."""
    P = I.tower(seed, seed + 1)
    x, y = at or (P.W / 2 + 40.0, P.core[0][3] + 60.0)
    clear = lambda q: q[2] < x - 40 or q[0] > x + 140 or q[3] < y - 28 or q[1] > y + 100                                 # noqa: E731
    P.walls, P.lines = [q for q in P.walls if clear(q)], [q for q in P.lines if clear(q)]
    P.cols = [q for q in P.cols if clear(q)]
    return P, (x, y)


def with_bath(P, at, change=lambda q: q):
    Q = P.copy()
    walls, lines = bath(*at)
    Q.walls, Q.lines = P.walls + [change(q) for q in walls], P.lines + [change(q) for q in lines]
    return Q


def laid(seed, change):
    P, at = floor(seed)
    c = I.pack("P", with_bath(P, at), with_bath(P, at, change), seed)
    rg, used, why = I.judge(c["kind"], c["A"], c["O"], c["els"], c["bods"])
    assert used, why
    return c, rg, at


def on_plan(c, x, y):
    return tuple(float(v) for v in c["fa"](np.array([[x, y]]))[0])


MOVES = [(8.0, 0.0), (-10.0, 0.0), (0.0, 12.0), (-18.0, 0.0), (24.0, 0.0)]


@pytest.mark.parametrize("by", MOVES)
@pytest.mark.parametrize("seed", SEEDS)
def test_one_bath_drawn_elsewhere_is_named_with_its_distance(seed, by):
    c, rg, (x, y) = laid(seed, lambda q: (q[0] + by[0], q[1] + by[1], q[2] + by[0], q[3] + by[1]))
    got = rg["parts"]["elsewhere"]
    assert got and all(g["way"] == "" and np.abs(np.subtract(g["by_in"], by)).max() <= 1.5 for g in got), got
    assert PARTS.part_at(rg, *on_plan(c, x + 45 + by[0], y + 30 + by[1]))[0] != PARTS.AGREES


@pytest.mark.parametrize("seed", SEEDS)
def test_one_bath_in_the_other_hand_is_named(seed):
    P, (x, _y) = floor(seed)
    c, rg, (_x, y) = laid(seed, lambda q: (2 * x + 97 - q[2], q[1], 2 * x + 97 - q[0], q[3]))
    assert [g["way"] for g in rg["parts"]["elsewhere"]] == ["mirrored left to right"], rg["parts"]["elsewhere"]
    # nothing in the bath is said to agree, at its party wall either: that wall is alike in both
    got = {(u, v): PARTS.part_at(rg, *on_plan(c, x + u, y + v))[0] for u in (15, 48, 82) for v in (12, 35, 55)}
    assert PARTS.AGREES not in got.values(), got


@pytest.mark.parametrize("seed", SEEDS)
def test_the_same_bath_in_its_place_agrees(seed):
    c, rg, (x, y) = laid(seed, lambda q: q)
    assert not rg["parts"]["elsewhere"]
    assert PARTS.part_at(rg, *on_plan(c, x + 45, y + 30))[0] == PARTS.AGREES


def test_a_room_alike_in_a_mirror_is_called_a_move():
    """Two basins side by side in a square of walls: moved 14 in it lies on the plan's moved back, and mirrored about a line too."""
    P, (x, y) = floor(201)
    walls = [(x, y, x + 100, y + 5), (x, y + 75, x + 100, y + 80), (x, y + 5, x + 5, y + 75), (x + 95, y + 5, x + 100, y + 75)]
    lines = [s for a in (20, 60) for b in (15, 45) for s in I.rect((x + a, y + b, x + a + 20, y + b + 20))]
    A, Q = P.copy(), P.copy()
    A.walls, A.lines = P.walls + walls, P.lines + lines
    Q.walls, Q.lines = P.walls + I.move(walls, 14.0), P.lines + I.move(lines, 14.0)
    c = I.pack("P", A, Q, 201)
    rg, used, why = I.judge(c["kind"], c["A"], c["O"], c["els"], c["bods"])
    got = rg["parts"]["elsewhere"]
    assert used and got and all(g["way"] == "" and abs(g["by_in"][0] - 14) <= 1.5 for g in got), (why, got)


def test_what_would_lie_as_well_elsewhere_is_of_no_known_place():
    """A store with rows of shelves 6 in apart and nothing else within its walls' reach: moved a row on, it lies on the plan as well."""
    P, _at = floor(201)
    x, y = P.W / 2 + 20.0, P.core[0][3] + 32.0
    P.walls = [q for q in P.walls if q[2] < x - 40 or q[0] > x + 260 or q[3] < y - 3 or q[1] > y + 160]
    P.lines = [q for q in P.lines if q[2] < x - 40 or q[0] > x + 260 or q[3] < y - 3 or q[1] > y + 160] + [
        (x - 10.0, y + 10 + 6.0 * k, x + 230, y + 10 + 6.0 * k) for k in range(22)]
    c = I.pack("P", P, P, 201)
    rg, used, why = I.judge(c["kind"], c["A"], c["O"], c["els"], c["bods"])
    assert used, why
    at = on_plan(c, x + 110, y + 75)
    assert PARTS.part_at(rg, *at)[0] in (PARTS.NOT_TOLD, PARTS.NOTHING_THERE), PARTS.part_at(rg, *at)
    assert PARTS.beside(rg, *at, "P-201")


def test_the_list_says_it_in_one_line_a_set():
    rg = {"parts": {"cell": 30.0, "origin": [0.0, 0.0], "rows": ["?1", "?."], "elsewhere": [], "least": {"0,0": 9, "0,1": 12}}}
    ref = {"page_id": "a", "sheet_number": "A-101.00"}
    rows = [{"record_type": "stack", "track": "t", "plumbing_sheet": "P-201.00", "a_sheet": ref, "registration": rg,
             "footprint_arch": {"type": "circle", "x": x, "y": y, "r": 2.0}} for x, y in ((10, 10), (12, 12), (10, 40), (40, 10), (40, 40))]
    got = [g for g in CP.not_held(rows) if "does not tell" in g["what"]]
    assert len(got) == 1 and "A move of up to 12 in would not show: P-201 on A-101, 3 of 5." in got[0]["why"], got


def test_the_size_that_would_not_show_is_itself_one_of_those():
    """"Less than 12 in" was said where a move of 12 in did not show either."""
    rg = {"parts": {"cell": 30.0, "origin": [0.0, 0.0], "rows": ["?"], "elsewhere": [], "least": {"0,0": 12}}}
    assert PARTS.beside(rg, 10, 10, "P-201").endswith("a move of up to 12 in would not show")
    assert PARTS.length_words(plan_shift.FAR_IN) in PARTS.not_told_words(None)


def test_sheets_of_which_the_same_is_said_are_listed_once_under_it():
    rg = lambda least: {"parts": {"cell": 30.0, "origin": [0.0, 0.0], "rows": ["?"], "elsewhere": [], **({"least": {"0,0": least}} if least else {})}}  # noqa: E731
    rows = [{"record_type": "stack", "track": "t", "plumbing_sheet": f"P-20{n}.00", "a_sheet": {"page_id": f"a{n}", "sheet_number": f"A-10{n}.00"},
             "registration": rg(9 if n == 5 else None), "footprint_arch": {"type": "circle", "x": 10, "y": 10, "r": 2.0}} for n in range(1, 6)]
    (got,) = [g for g in CP.not_held(rows) if "does not tell" in g["what"]]
    assert got["why"].count("would not show") == 1 and got["why"].count("might not show") == 1, got["why"]
    assert all(f"P-20{n} on A-10{n}, 1 of 1" in got["why"] for n in range(1, 6)) and len(got["why"]) < 360, got["why"]


@pytest.mark.parametrize("by", [(-36.0, 0.0), (0.0, 36.0), (44.0, 0.0), (0.0, -52.0), (30.0, 30.0)])
def test_a_bath_drawn_farther_off_than_the_moves_that_are_tried_agrees_nowhere(by):
    """Its room's walls lie on the plan and no move up to 2 ft fits better; its fixtures stand on the plan's in the next room."""
    room = np.array(I.rect((100, 100, 220, 200)) + I.rect((95, 95, 225, 205)) + [
        (100, 185, 130, 185), (130, 185, 130, 200), (190, 100, 190, 115), (190, 115, 220, 115)], float)
    fixtures = np.array(I.rect((140, 130, 176, 162)) + I.rect((145, 136, 170, 156)) + I.rect((150, 141, 164, 151)), float)
    told = lambda sheet: plan_shift.told(plan_shift.Laid(np.vstack([room, fixtures]), sheet, np.zeros(2), (11, 11), 30.0))["within"][5, 4]       # noqa: E731
    assert told(np.vstack([room, fixtures])) <= plan_shift.WITHIN_IN
    assert told(np.vstack([room, fixtures + np.tile(by, 2)])) == plan_shift.NO_MOVE


@pytest.mark.parametrize("one, two", [((8.0, 0.0), (10.0, 0.0)), ((-12.0, 0.0), (-14.0, 0.0)), ((0.0, 14.0), (0.0, 12.0))])
def test_two_baths_moved_nearly_alike_are_two_parts(one, two):
    P, (x, y) = floor(203)
    walls, lines = zip(*(bath(*at) for at in ((x, y), (x, y - 420.0))))
    clear = lambda q: q[2] < x - 40 or q[0] > x + 140 or q[3] < y - 448 or q[1] > y - 320                               # noqa: E731
    P.walls, P.lines, P.cols = [q for q in P.walls if clear(q)], [q for q in P.lines if clear(q)], [q for q in P.cols if clear(q)]
    move = lambda q, by: (q[0] + by[0], q[1] + by[1], q[2] + by[0], q[3] + by[1])                                         # noqa: E731
    A, Q = P.copy(), P.copy()
    A.walls, A.lines = P.walls + walls[0] + walls[1], P.lines + lines[0] + lines[1]
    Q.walls = P.walls + [move(q, by) for ws, by in zip(walls, (one, two)) for q in ws]
    Q.lines = P.lines + [move(q, by) for ls, by in zip(lines, (one, two)) for q in ls]
    c = I.pack("P", A, Q, 203)
    rg, used, why = I.judge(c["kind"], c["A"], c["O"], c["els"], c["bods"])
    assert used, why
    for by, at in ((one, y), (two, y - 420.0)):
        state, k = PARTS.part_at(rg, *on_plan(c, x + 48 + by[0], at + 30 + by[1]))
        assert state == PARTS.ELSEWHERE and np.abs(np.subtract(rg["parts"]["elsewhere"][k]["by_in"], by)).max() <= 1.5, (by, state, rg["parts"]["elsewhere"])


# -- walls and columns of the structure ------------------------------------------------------------------------------------------------

def wall(x, y, length, thick, up=False):
    return (np.array([x, y], float), np.array([0.0, 1.0] if up else [1.0, 0.0]), float(length), float(thick))


#: walls of a floor far from the one asked about, in the plan and the structure alike
OTHERS = [wall(0, -300, 200, 8), wall(0, 300, 240, 8), wall(-300, 0, 180, 8, True), wall(300, 0, 220, 8, True)]


def asked(member, bodies=(), lines=()):
    M, B = [member] + OTHERS, list(bodies) + OTHERS
    stands = np.array([0.0 if not any(ST._stand_in(member, b) for b in bodies) else 1.0] + [1.0] * len(OTHERS))
    return ST._walls_apart(M, stands, B, np.asarray(list(lines) or [(900, 900, 901, 900)], float))


@pytest.mark.parametrize("by", [8.0, -10.0, 14.0, 24.0])
def test_two_loose_lines_hold_no_wall(by):
    """A shear wall moved across lies between a line of something else on each side: it is named where its own wall stands bare."""
    loose = [(-90, by - 6, 95, by - 6), (-120, by + 7, 60, by + 7)]
    got = asked(wall(0, by, 118, 6), [wall(0, 0, 118, 8)], loose)
    assert len(got["apart"]) == 1 and abs(got["apart"][0]["by"][1] - by) <= 0.1, got


def test_between_loose_lines_only_its_place_is_not_told():
    got = asked(wall(0, 0, 118, 6), [], [(-90, -6, 95, -6), (-120, 7, 60, 7)])
    assert got["untold"] == [0] and not got["apart"] and not got["bare"] and not got["rooms"], got


def test_a_wall_drawn_in_lines_holds_the_structures():
    """Two faces as far apart as it is thick, closed at an end: the plan's reader has no body for a wall at a slant."""
    lines = [(-59, -5, 59, -5), (-59, 5, 59, 5), (59, -5, 59, 5)]
    got = asked(wall(0, 0, 118, 10), [], lines)
    assert got["untold"] == [] and got["ends"] == [0] and not got["bare"] and not got["apart"], got
    assert asked(wall(0, 0, 118, 10), [], lines + [(-59, -5, -59, 5)])["ends"] == []                   # ... at both ends: its place is told


def test_moved_off_one_drawn_in_two_pieces_it_is_named():
    got = asked(wall(0, 9, 100, 6), [wall(-26, 0, 48, 8), wall(26, 0, 48, 8)])
    assert len(got["apart"]) == 1 and abs(got["apart"][0]["by"][1] - 9) <= 0.1, got


@pytest.mark.parametrize("by", [8.0, -12.0, 24.0, 30.0])
def test_a_wall_slid_along_itself_is_told_by_its_ends(by):
    got = asked(wall(by, 0, 118, 6), [wall(0, 0, 118, 8)])
    assert len(got["apart"]) == 1 and abs(got["apart"][0]["by"][0] - by) <= 0.1, got


def test_in_a_longer_wall_its_ends_are_not_told():
    got = asked(wall(0, 0, 118, 6), [wall(0, 0, 400, 8)])
    assert got["ends"] == [0] and not got["apart"] and not got["bare"], got
    got = asked(wall(0, 0, 118, 6), [wall(0, 0, 400, 8)], [(-59, -4, -59, 4), (59, -4, 59, 4)])        # ... unless the plan closes it there
    assert got["ends"] == [], got


def test_a_wall_out_of_the_face_of_its_wall_by_more_than_a_finish_is_named():
    """Within the plan's wall, or a finish out of it, it is the same wall; 4 in out of it is said, inch by inch."""
    for by, said in ((0.0, None), (3.0, None), (-4.0, 4.0), (4.5, 4.5)):
        got = asked(wall(0, by, 118, 8), [wall(0, 0, 118, 8)])
        assert not got["apart"] and got["out"].get(0) == said, (by, got)
    assert asked(wall(0, 3, 118, 6), [wall(0, 0, 118, 12)])["out"] == {}                               # inside a thicker one


def test_the_list_says_which_columns_and_walls_nothing_confirms():
    ref = lambda n: {"page_id": n, "sheet_number": n}                                                                     # noqa: E731
    told = lambda **k: {"columns": 0, "columns_of": None, "walls_of": 4, "walls_untold": 0, "walls_ends": 0, "walls_out": [], "says": [], **k}       # noqa: E731
    row = lambda s, a, t, **k: {"track": "t", "s_sheet": ref(s), "a_sheet": ref(a), "registration": {"usable": True, "structure_told": t, **k}}  # noqa: E731
    rows = [row("S-102.00", "A-101.00", told(columns=9, columns_of=11, walls_ends=3)), row("S-103.00", "A-102.00", told(columns=2, columns_of=2, walls_untold=1)),
            row("S-104.00", "A-103.00", told(walls_out=["an 8 in shear wall 7 ft long, 4 in"]))]
    (got,) = CP.structure_not_held(rows + rows)
    for w in ("in no column of the architect's: S-102 on A-101, 9 of 11; S-103 on A-102, 2 of 2.", "only loose lines: S-103 on A-102, 1 of 4.",
              f"a slide of {ST.TOLD_IN + 1} in or more might not be seen): S-102 on A-101, 3 of 4.", "S-104 on A-103, an 8 in shear wall 7 ft long, 4 in.",
              f"up to about {ST.OUT_OF_IN - 0.5:.0f} in out of its face, is taken for the same wall"):
        assert w in got["why"], (w, got["why"])
    assert C.check_gated(rows, [], [])["limits"].count(got) == 1
    assert CP.structure_not_held([dict(rows[0], registration={"usable": True})]) == []


def framed(seed, change=lambda P, cols: cols):
    P = I.tower(seed, seed + 1)
    Q = P.copy()
    Q.cols = change(P, list(P.cols))
    c = I.pack("S", P, Q, seed, S=I.framing(Q, seed) + I.rects(P.ext + P.walls))
    rg, used, _why = I.judge(c["kind"], c["A"], c["O"], c["els"], c["bods"])
    return P, rg if used else None


@pytest.mark.parametrize("by", [(24.0, 0.0), (0.0, 48.0), (-60.0, 0.0)])
def test_a_column_in_no_column_of_the_plan_is_named_and_the_columns_do_not_agree(by):
    said = 0
    for seed in (201, 202, 203, 204, 205, 206):
        move = lambda P, cols: [tuple(v + by[i % 2] for i, v in enumerate(q)) if k == 7 else q for k, q in enumerate(cols)]      # noqa: E731
        P, rg = framed(seed, move)
        if rg is None:
            continue
        got = rg.get("columns_apart")
        assert got and len(got) == 1 and " x " in got[0]["name"], got
        assert any(f"1 of the structure's {len(P.cols)} columns stands in no column" in r and got[0]["name"] in r for r in rg["remarks"]), rg["remarks"]
        assert not str(rg.get("confirmation") or "").startswith("the columns"), rg["confirmation"]
        assert (rg["structure_told"]["columns"], rg["structure_told"]["columns_of"]) == (1, len(P.cols))
        said += 1
    assert said >= 3


def test_columns_that_all_stand_are_not_named():
    assert all(rg is None or not rg.get("columns_apart") for _P, rg in map(framed, (201, 202, 203)))


# -- the ledger of the pages, and what was ruled on one drawing -------------------------------------------------------------------------

def test_a_framing_sheet_on_a_floor_without_plumbing_is_said():
    a = lambda n: {"page_id": f"a{n}", "sheet_number": f"A-10{n}.00"}                                                     # noqa: E731
    frame = [{"track": "t", "s_sheet": {"sheet_number": f"S-10{n}.00"}, "a_sheet": a(n)} for n in (1, 2, 3)]
    pipes = [{"track": "t", "plumbing_sheet": "P-201.00", "a_sheet": a(1)}]
    (got,) = C.no_pipes_there(frame, pipes)
    assert got["why"] == "No plumbing sheet lies on the floor of S-102.00 (A-102.00), S-103.00 (A-103.00): nothing was compared there."
    assert C.no_pipes_there(frame[:1], pipes) == []


def risers(digest=None):
    at = {"P-201.00": 100.0, "P-202.00": 100.0, "P-203.00": 100.0, "P-204.00": 100.0 + 23.8 * 1.5, "P-205.00": 100.0 + 23.8 * 1.5}
    return [{"record_type": "stack", "track": "t", "tag_id": "V-4", "plumbing_sheet": s, "plumbing_page_id": s, "file_digest": digest,
             "a_sheet": {"page_id": f"a{k}", "sheet_title": f"{k + 1} FLOOR PLAN"}, "arch_page_id": f"a{k}", "floors": [f"FLOOR_{k + 1}"],
             "footprint_arch": {"type": "circle", "x": x, "y": 50.0, "r": 3.0}} for k, (s, x) in enumerate(at.items())]


def test_what_was_ruled_on_one_drawing_acts_on_that_drawing_only():
    """The same tag, sheet numbers and distance in another job's file, or in rows that name no file, stay a question."""
    digest, tag, sheets, _off = C.RULED_DRAFTING[0]
    for file in (None, C.file_digest("another file's hash")):
        out, ask = C.riser_places(risers(file))
        assert not out and {k[1] for k in ask} >= set(sheets), (file, out)
    out, ask = C.riser_places(risers(digest))
    assert {k[1] for k in out} == set(sheets) and {k[2] for k in out} == {tag} and not ask


def test_the_file_of_a_row_comes_from_its_page():
    rows = C.of_their_files(risers(), [{"page_id": "P-201.00", "file_hash": "abc"}, {"page_id": "P-202.00"}])
    assert [r["file_digest"] for r in rows] == [C.file_digest("abc")] + [None] * 4 and "abc" not in str(rows)
