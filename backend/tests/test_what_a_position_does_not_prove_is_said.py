"""Invented sheets (tests/invented_plans.py) that the outline, the columns, the lot and the core lay in the right place and that are
still not the plan's: another building's walls, a core that stands elsewhere, the other hand of a floor, a structure nothing was
compared with. Each is refused with its own reason, or stands with what is not known said beside it."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib import plan_align as AL, plan_clash as C, plan_derive as D, plan_stacks as SK, plan_structural as ST  # noqa: E402
from tests import invented_plans as I  # noqa: E402
from tests import test_the_wall_check_compares_whole_walls as W  # noqa: E402


def result(c):
    rg, used, why = I.judge(c["kind"], c["A"], c["O"], c["els"], c["bods"])
    return rg, used, why


def lot(P):
    return I.rect((-40.0, 0.0, P.W + 60.0, P.D + 300.0))


# ── whose walls a sheet draws ──────────────────────────────────────────────

def another_inside(seed):
    """Another building's flats and corridors in the shell, on the bays and round the core of this one."""
    P = I.tower(seed, seed + 1, nx=6, ny=3)
    R = I.tower(seed + 5000, seed + 5001, xs=P.xg, ys=P.yg, flats=6)
    x0, y0, x1, y1 = P.core[0]
    clear = lambda S: [q for q in S if q[2] < x0 or q[0] > x1 or q[3] < y0 or q[1] > y1]      # noqa: E731
    Q = P.copy()
    Q.walls = clear(R.walls)
    return P, Q


@pytest.mark.parametrize("seed", [101, 103, 105, 109])
def test_a_plumbing_sheet_over_another_buildings_walls_is_not_proven(seed):
    P, Q = another_inside(seed)
    rg, used, why = result(I.pack("P", P, Q, seed, truth="wrong", xa=lot(P), S=I.underlay(Q, seed, keep=1.0) + lot(Q)))
    assert not used and "of the parts of the building that the sheet draws walls in agree with the plan's" in why, why


@pytest.mark.parametrize("seed", [101, 103, 105, 109])
def test_the_sheet_drawn_over_this_plan_is_proven(seed):
    P, _Q = another_inside(seed)
    c = I.pack("P", P, P, seed, xa=lot(P), S=I.underlay(P, seed) + lot(P))
    rg, used, why = result(c)
    assert used and I.error_in(rg, c["fa"], c["fo"], c["pts"]) <= rg["max_in"] + 0.15 and not rg.get("remarks"), why


def test_a_plan_of_the_ground_under_the_slab_draws_no_walls_of_the_floor():
    P, Q = another_inside(103)
    c = I.pack("P", P, Q, 103, S=I.underlay(Q, 103, keep=1.0))
    c["O"]["below_slab"] = True
    assert "it is of another building" not in result(c)[2]
    c["O"]["below_slab"] = False
    assert "it is of another building" in result(c)[2]


# ── a part of the building that stands elsewhere ───────────────────────────

@pytest.mark.parametrize("seed,by", [(101, 18.0), (102, 36.0), (103, 60.0), (112, 8.0)])
def test_a_core_the_plan_has_elsewhere_is_said_with_its_distance_and_the_rest_of_the_sheet_stands(seed, by):
    P = I.tower(seed, seed + 1, nx=5 + seed % 2, ny=3)
    Q = P.copy()
    Q.conc, Q.stair = I.move(P.conc, by), I.move(P.stair, by)
    c = I.pack("P", P, Q, seed, truth="core", keep=1.0)
    rg, used, why = result(c)
    assert used, why
    parts = rg["parts"]["elsewhere"]
    if by < 12.0:                   # near a finish: it is said by the distance the two agree within, or as a part
        assert parts or "".join(rg["parts"]["rows"]).count("x") + rg["parts"]["within_in"] > 0
        return
    assert len(parts) == 1 and not parts[0]["way"] and abs(np.hypot(*parts[0]["by_in"]) - by) <= 2.0, parts
    x0, y0, x1, y1 = parts[0]["box"]
    core = np.asarray(P.core[0], dtype=float)
    x, y = c["fa"](((core[:2] + core[2:]) / 2)[None])[0]
    assert x0 < x < x1 and y0 < y < y1                                              # the box is round the core
    assert "has one part about" in " ".join(rg["remarks"])


def test_what_a_moved_part_means_depends_on_what_the_two_sheets_are():
    """Between two floors flats differ: nothing. On a sheet whose structure is compared by itself it is the background's, on a plumbing
    sheet the sheet's: said there, and never against the place of the rest."""
    P = I.tower(103, 104, nx=6, ny=3)
    Q = P.copy()
    Q.conc, Q.stair = I.move(P.conc, 60.0), I.move(P.stair, 60.0)
    c = I.pack("P", P, Q, 103, truth="core", keep=1.0)
    a, o = AL._features(c["A"], 1.5, 0), AL._features(c["O"], 1.5, 0)
    p = AL.read_placement(a, o, next(t for t, _q in AL.screened(a, o)))
    p["rotation"] = 0
    beside = lambda **kw: AL._said_beside(a, o, p, None, ("columns", "outline"), **kw)                # noqa: E731
    got = beside(traces=True)
    assert not got["why"] and got["parts"]["elsewhere"] and "the sheet has one part about 5 ft" in got["says"][0], got["says"]
    got = beside(traces=False, walls_follow=True)
    assert not got["why"] and "background" in got["says"][0] and "about 5 ft" in got["says"][0], got["says"]
    got = beside(traces=False, floors=True)
    assert not got["why"] and not got["says"]


def label(x, y, w=56.0, h=32.0, rows=0):
    """The box of a flat's label, a line drawn double, with rows as a small table has them."""
    out = I.rect((x, y, x + w, y + h)) + I.rect((x + 0.7, y + 0.7, x + w - 0.7, y + h - 0.7))
    return out + [(x, y + h * k / (rows + 1), x + w, y + h * k / (rows + 1)) for k in range(1, rows + 1)]


@pytest.mark.parametrize("seed,rows,control", [(103, 0, False), (105, 3, False), (109, 0, True)])
def test_the_labels_of_the_flats_are_no_part_of_the_building(seed, rows, control, monkeypatch):
    """Both sheets label the flats, each where it has room: four boxes set alike elsewhere are no core that stands elsewhere."""
    if control:                     # the count alone finds them: it is what they are that says they are none
        monkeypatch.setattr(AL, "SYMBOL_IN", 0.0)
    P = I.tower(seed, seed + 1, nx=6, ny=3)
    at = [(P.W * f + 60.0, P.D * g + 40.0) for f, g in ((0.12, 0.1), (0.62, 0.1), (0.12, 0.6), (0.62, 0.6))]
    rg, used, why = result(I.pack("P", P, P, seed, S=I.underlay(P, seed) + [q for x, y in at for q in label(x, y, rows=rows)],
                                   xa=[q for x, y in at for q in label(x + 3.0, y + 86.0, rows=rows)]))
    assert used and not (rg.get("parts") or {}).get("elsewhere"), why
    assert ("7.2 ft from where" in " ".join(rg.get("remarks") or ())) is control, rg.get("remarks")


def members(polys, dx=0.0, dy=0.0):
    return [[[x + dx * W.PPI, y + dy * W.PPI] for x, y in p] for p in polys]


#: a second core of four walls, clear of W.WALLS
CORE = [W.v(1000, 120, 330), W.v(1180, 120, 330), W.h(120, 1000, 1180), W.h(330, 1000, 1140)]


def test_a_core_of_the_structure_that_the_plan_has_elsewhere_refuses_it():
    arch = {"bodies": W.bodies(W.WALLS + members(CORE, 40.0))}
    assert W.check(W.elements(W.WALLS + members(CORE, 40.0)), arch, W.fit())["ok"]
    got = W.check(W.elements(W.WALLS + CORE), arch, W.fit())
    assert not got["ok"] and "3.3 ft away" in got["why"] and "one offset cannot place both" in got["why"], got


def test_a_core_a_few_inches_off_is_in_the_tolerance():
    arch = {"bodies": W.bodies(W.WALLS + members(CORE, 5.0))}
    got = W.check(W.elements(W.WALLS + CORE), arch, W.fit())
    assert not got["ok"] or got["doubt_in"] >= 5.0, got


# ── what the lot does not say ──────────────────────────────────────────────

LOT = {"box": [40.0, 95.0, 900.0, 700.0], "off_in": 0.1, "ppi": W.PPI}


def test_on_the_same_lot_walls_off_together_are_no_finish():
    """5 in all one way: a finish thickens a wall to its own side. The lot cannot say which of the two drawings has it right."""
    for by in (3.0, 5.0, 7.0):
        got = W.check(W.elements(W.WALLS), {"bodies": W.bodies(members(W.WALLS, by, 0.0))}, W.fit(("outline", "walls"), lot=LOT))
        assert not got["ok"] or got["doubt_in"] >= by - 0.1, (by, got)


def test_on_the_same_lot_a_structure_that_stands_in_few_walls_is_not_proven():
    far = [W.v(x, 520, 690) for x in (150, 320, 560, 700, 860)]
    reg = W.fit(("outline", "walls"), lot=LOT)
    assert W.check(W.elements(W.WALLS), {"bodies": W.bodies(W.WALLS)}, reg)["ok"]
    finished = [[[x + dx * W.PPI, y + dy * W.PPI] for x, y in p] for p, (dx, dy) in zip(W.WALLS, [(-4, 0), (4, 0), (4, 0), (0, -4), (0, 4), (0, 4)])]
    got = W.check(W.elements(W.WALLS[:3] + far), {"bodies": W.bodies(finished)}, reg)
    assert not got["ok"], got


def test_a_structure_compared_with_nothing_is_not_proven_by_the_lot():
    got = W.check(W.elements(W.WALLS), {"bodies": W.bodies([], why="the wall reader reads no wall on the A plan")}, W.fit(("outline", "walls"), lot=LOT))
    assert not got["ok"] and "compared with nothing" in got["why"] and "reads no wall" in got["why"], got
    assert "not that this structure is this plan's" in got["why"]


def test_what_of_the_structure_stands_in_no_wall_is_said_with_the_position():
    more = [W.v(x, 120, 330) for x in (1000, 1150, 1290)]
    reg = W.fit()
    got = W.check(W.elements(W.WALLS + more), {"bodies": W.bodies(W.WALLS)}, reg)
    rg = ST.with_wall_check(reg, got)
    assert got["ok"] and rg["remarks"] and AL.position_basis(rg).count("where the architect's plan has no wall") == 3, got


def test_a_lot_that_lies_elsewhere_is_said_or_refuses():
    far = {"off_in": 60.0}
    assert AL._lot_apart({"off_in": 2.0}, 0, ()) == (None, None) == AL._lot_apart(None, 180, ())
    assert "speaks against" in AL._lot_apart(far, 180, ("columns", "walls"))[0] and "speaks against" in AL._lot_apart(far, 0, ("walls", "corners"))[0]
    why, says = AL._lot_apart(far, 0, ("columns", "walls"))
    assert why is None and "5.0 ft" in says
    P = I.tower(101, 102, nx=6, ny=3)
    rg, used, why = result(I.pack("P", P, P, 101, xa=lot(P), S=I.underlay(P, 101) + I.move(lot(P), 60.0)))
    assert used and "do not agree on where the building stands on its lot" in AL.position_basis(rg), why


# ── which hand ─────────────────────────────────────────────────────────────

def test_a_structure_the_same_both_ways_is_not_proven_when_the_sheets_other_lines_say_the_other_hand():
    b, w = [W.v(100, 100, 400), W.v(700, 100, 400), W.h(100, 100, 700), W.h(400, 100, 700)], [W.v(400, 100, 400)]
    arch = {"bodies": W.bodies(b + w)}
    way = next(iter(AL.MIRRORED))
    assert W.check(W.elements(b + w), arch, W.fit())["ok"]
    assert W.check(W.elements(b + w), arch, W.fit(other_way=[way, 10, 300]))["ok"]
    got = W.check(W.elements(b + w), arch, W.fit(other_way=[way, 300, 10]))
    assert not got["ok"] and way in got["why"], got


# ── a sheet stretched one way ──────────────────────────────────────────────

def test_the_stated_tolerance_never_lies_under_what_was_measured():
    away = {"gain": 9.0, "more_in": 9e3, "scales": [0.002, 0.0], "turn": 0.0, "worst_in": 1.4, "columns_off_in": 0.0}
    assert AL._believed(away) and AL._widened(1.2, away) == 1.4 and AL._widened(1.6, away) == 1.6


def test_scales_that_fit_as_well_are_as_likely():
    """Lines that end in the first third of the sheet do not tell 0.2% from 0.5%: the far corner is known no better than by the widest."""
    P = I.tower(219, 220, nx=6, ny=3)
    S = [q for q in I.underlay(P, 219, keep=1.0) if max(q[0], q[2]) < P.W * 0.55] + I.rect((0, 0, P.W, P.D))
    for e in (0.004, -0.005):
        c = I.pack("P", P, P, 219, S=S, sx=e)
        rg, used, _why = result(c)
        assert not used or I.error_in(rg, c["fa"], c["fo"], c["pts"]) <= rg["max_in"] + 0.15, rg


# ── the reason that is given ───────────────────────────────────────────────

def test_the_reason_is_the_places_own_and_the_place_is_the_reasons():
    """With one scale proven every standard scale is tried. What is said is why the nearest place does not hold, not that no scale fits, and the
    offset beside it is that place's, not the corner count's of another."""
    P, Q = another_inside(103)
    c = I.pack("P", P, Q, 103, S=I.underlay(Q, 103, keep=1.0), sa="1/4", so="3/16", known=(1, 0))
    rg, used, why = result(c)
    assert not used and "no standard scale lines the sheets up" not in rg["refused"], rg["refused"]
    assert "anchor" not in rg["refused"] and "off the scale" not in rg["refused"], rg["refused"]       # the corner count's, of another place
    assert rg["ratio"] == pytest.approx(1.3333, abs=0.01) and "1.33 times its drawn size" in rg["refused"], rg
    assert I.error_in(rg, c["fa"], c["fo"], c["pts"]) < 2.0


def test_the_clash_list_gives_the_rows_own_reason():
    for key in ("refused", "verdict"):
        assert "the core stands elsewhere" in C._floors_problem({"usable": False, key: "the core stands elsewhere"})
    assert "a; b" in C._floors_problem({"usable": False, "why_not": ["a", "b"]})
    assert "register_offset" in C._floors_problem({"usable": False})


# ── what is not compared ───────────────────────────────────────────────────

def sheet_ref(n):
    return {"page_id": n, "file_id": "f", "page_number": 1, "sheet_number": n, "sheet_title": n}


def structure(kind, poly, level="FLOOR_1", **attrs):
    return {"track": "t", "level": level, "element": kind, "label": kind, "s_sheet": sheet_ref("S-101"), "a_sheet": sheet_ref("A-101"),
            "polygon_a": poly, "attrs": attrs}


def stack(tag, x, y, **kw):
    return dict({"record_type": "stack", "track": "t", "tag_id": tag, "plumbing_sheet": "P-101", "a_sheet": sheet_ref("A-101"),
                 "footprint_arch": {"type": "circle", "x": x, "y": y, "r": 3.0}}, **kw)


def test_a_stack_in_a_column_is_not_passed_over_in_silence():
    box = lambda x, y, w, h: [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]                 # noqa: E731
    rows = [structure("column", box(0, 0, 30, 30)), structure("column", box(100, 0, 30, 30)), structure("wall", box(0, 100, 200, 10)),
            structure("shear_wall", box(0, 200, 200, 10)), structure("wall", box(0, 300, 200, 10), drawn_as="below")]
    got = C.members_not_compared(rows, [stack("V-1", 15, 15), stack("S-2", 60, 60)])
    assert len(got) == 1 and "2 columns and 1 wall" in got[0]["reason"] and "V-1 of P-101 in a column" in got[0]["reason"], got
    assert "S-2" not in got[0]["reason"] and got[0]["stacks_inside"] == 1
    assert not C.members_not_compared(rows, [stack("V-1", 15, 15, a_sheet=sheet_ref("A-102"))])       # no pipe on that plan
    # another floor's stack of a typical plan stands in nothing of this floor
    assert "V-1" not in C.members_not_compared(rows, [stack("V-1", 15, 15, floors=["FLOOR_2"])])[0]["reason"]


def test_a_riser_two_neighbouring_floors_hold_elsewhere_stays_a_flag_and_is_asked_about():
    rows = [stack("V-4", 100.0 if n < 4 else 140.0, 50.0, plumbing_sheet=f"P-20{n}", a_sheet=sheet_ref(f"A-10{n}"), plumbing_page_id=f"P-20{n}")
            for n in range(1, 6)]
    wall = structure("shear_wall", [[130, 0], [150, 0], [150, 100], [130, 100]], level="FLOOR_4")
    res = C.check([dict(wall, a_sheet=sheet_ref("A-104"))], rows)
    assert not res["inconsistencies"] and [s["tag_id"] for f in res["flags"] for s in f["stacks"]] == ["V-4"], res
    C.say_two_places(res["flags"], rows)
    assert res["flags"][0]["riser_says"] == ["V-4 is drawn at one place on P-201, P-202, P-203 and 27 in away on P-204, P-205: "
                                             "ask which is right, or whether it steps."], res["flags"][0]


def test_the_limits_name_no_sheet_and_no_material_of_one_project():
    text = " ".join(f"{l['what']} {l['why']}" for l in C.STANDING_LIMITS)
    import re
    assert not re.search(r"\b[A-Z]-\d{3}\b", text) and "cold-formed" not in text


def test_a_tag_without_its_leader_says_what_was_looked_for():
    page = {"sheet_number": "P-101", "sheet_title": "FIRST FLOOR", "page_id": "p"}
    row = SK.stack_rows("t", page, None, [{"x": 1.0, "y": 2.0, "id": "V-1", "letter": "V", "number": "1", "leaders": []}], None, False, [], refused="x")[0]
    assert row["status"] == "no_leader" and "one style that is read" in row["reason"], row


# ── a partner by number that is no plan ────────────────────────────────────

def test_a_schedule_sheet_is_no_mechanical_plans_partner():
    pages = [{"sheet_number": n, "sheet_title": t} for n, t in (
        ("A-001.00", "FIRST FLOOR PLAN"), ("A-100.00", "WINDOW SCHEDULES"), ("A-101.00", "SECOND FLOOR PLAN"),
        ("M-100.00", "FIRST FLOOR HVAC PLAN"), ("M-101.00", "SECOND FLOOR HVAC PLAN"))]
    got = D.pair_plan_sheets(pages)
    # the printed titles pair the floors (ruling: the title names the floor), whatever the numbers say
    assert [(a["sheet_number"], m["sheet_number"]) for a, m in got["pairs"]] == [("A-001.00", "M-100.00"), ("A-101.00", "M-101.00")]
    # with no architectural plan of its floor the schedule sheet that carries its number is still no partner, and it is said why
    got = D.pair_plan_sheets(pages[1:])
    assert [(a["sheet_number"], m["sheet_number"]) for a, m in got["pairs"]] == [("A-101.00", "M-101.00")]
    alone = {m["sheet_number"]: m["sheet_scope_why"] for m in got["unpaired_mech"]}
    assert "A-100.00 carries its number and is no plan of a floor" in alone["M-100.00"] and "outside" not in alone["M-100.00"]
    # a sheet that prints no title may be anything: it stays paired
    assert D.pair_plan_sheets([{"sheet_number": "A-100.00"}, {"sheet_number": "M-100.00", "sheet_title": "FIRST FLOOR HVAC PLAN"}])["pairs"]
