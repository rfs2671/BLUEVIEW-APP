"""THE SLEEVES OF ONE FLOOR, from made-up readings (no customer drawing): which pipes go through the slab, what size, where, what is in the way, and
what is not placed and why. The job's own sleeve sheet never reaches the drawing; it is only laid beside it afterwards."""
from __future__ import annotations

import copy
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib import plan_sleeve_compare as C  # noqa: E402
from lib import plan_sleeve_places as P  # noqa: E402
from lib import plan_sleeve_sizes as Z  # noqa: E402

PPI = 1.5
ORD = {"1": "FIRST", "2": "SECOND", "3": "THIRD", "4": "FOURTH"}
NOTE = {"up": "UP", "dn": "DN", "both": "UP&DN"}


def arch(f):
    return {"page_id": f"A{f}", "sheet_number": f"A-10{f}", "sheet_title": f"{ORD[f]} FLOOR PLAN" if f in ORD else "ROOF PLAN", "file_id": "f", "file_name": "a.pdf", "page_number": 1}


def base(f, sheet="P-10", **k):
    return dict({"plumbing_sheet": f"{sheet}{f}", "plumbing_page_id": f"{sheet}{f}", "plumbing_file": "p.pdf", "plumbing_page": 1, "a_sheet": arch(f),
                 "registration": {"usable": True, "scale": 1.0, "dx": 0.0, "dy": 0.0, "rms_in": 0.002, "max_in": 0.01, "anchors": 400}}, **k)


def riser(f, tag, service, x, y, note, tag_at=None, **k):
    """A tagged pipe; x, y in inches."""
    return base(f, record_type="stack", tag_id=tag, tag_system=service, pipe_systems=[service], status="located", at_arch=(x * PPI, y * PPI), stack_at=(x * PPI, y * PPI),
                tag_at=tag_at or (x * PPI + 60, y * PPI), note_strokes={"right": [note]} if note else None, note_ocr={}, **k)


def ends(f, *pts):
    return base(f, record_type="pipe_symbols", symbols=[dict({"x": x * PPI, "y": y * PPI, "at_arch": (x * PPI, y * PPI), "system": s}, **k) for x, y, s, k in pts])


def member(f, kind, x0, y0, x1, y1, tag=None, material="concrete", **k):
    q = [(x0 * PPI, y0 * PPI), (x1 * PPI, y0 * PPI), (x1 * PPI, y1 * PPI), (x0 * PPI, y1 * PPI)]
    return dict({"element": kind, "tag": tag, "level": f"FLOOR_{f}", "placement": "placed", "polygon_a": q, "polygon_s": q, "a_sheet": arch(f), "attrs": {"material": material},
                 "s_sheet": {"page_id": f"S{f}", "sheet_number": f"S-10{f}", "sheet_title": "FRAMING PLAN", "file_name": "s.pdf", "page_number": 1},
                 "registration": {"usable": True, "scale": 1.0, "dx": 0.0, "dy": 0.0, "rms_in": 0.002, "max_in": 0.01}}, **k)


def columns(f):
    """Seven columns no two of whose steps repeat, so two floors' plans can be laid over each other."""
    at = [(0, 0), (190, 7), (411, 3), (13, 260), (207, 291), (433, 277), (650, 145)]
    return [member(f, "column", x, y, x + 12, y + 18, tag=f"C{i}") for i, (x, y) in enumerate(at)]


GRID = {"status": "proven", "why": None, "ppi": PPI, "checks": [], "left_out": [], "lines": [
    {"name": n, "family": 0, "p1_pt": [x * PPI, -300.0], "p2_pt": [x * PPI, 900.0], "angle_deg": 90.0, "curved": False} for n, x in (("1", 0), ("2", 200), ("3", 420))] + [
    {"name": n, "family": 1, "p1_pt": [-300.0, y * PPI], "p2_pt": [1200.0, y * PPI], "angle_deg": 0.0, "curved": False} for n, y in (("A", 0), ("B", 270))]}


def build(plumbing, floors="123", structure=None, **k):
    st = [m for f in floors for m in columns(f)] if structure is None else structure
    k.setdefault("grids", {f"S{f}": GRID for f in floors})
    docs = P.build_floors(plumbing=plumbing, structure=st, scales={f"A{f}": PPI for f in floors}, **k)
    return {d["floor"]["key"]: d for d in docs}


def tags(d):
    return sorted(s["tag"] for s in d["sleeves"] if s["tag"])


def why(d, tag):
    return next(n["reason"] for n in d["not_placed"] if n["tag"] == tag)


# ── which pipes go through this slab ────────────────────────────────────────

def test_a_pipe_goes_through_the_slab_it_stands_on_and_not_the_one_it_starts_on():
    d = build([riser("1", "S-1", "sanitary", 100, 100, '4" UP'), riser("2", "S-1", "sanitary", 100.5, 100, '4" UP&DN'), riser("3", "S-1", "sanitary", 100, 100, '4" DN')])
    assert tags(d["1"]) == [] and "starts on this floor" in why(d["1"], "S-1")
    for f in "23":
        s, = d[f]["sleeves"]
        assert s["passes"]["basis"] == "both_floors" and s["passes"]["status"] == "proven"
        assert (s["pipe_size"]["status"], s["pipe_size"]["inches"]) == ("printed", 4.0)


def test_a_pipe_that_turns_below_the_slab_is_placed_by_its_own_note_only():
    d = build([riser("1", "V-9", "vent", 300, 60, '2" UP'), riser("2", "V-9", "vent", 340, 60, '2" UP&DN')])
    s, = d["2"]["sleeves"]
    assert s["passes"]["basis"] == "up_dn_note" and "3'-4\" away" in s["passes"]["text"] and any("do not agree" in c for c in s["confirm"])


def test_a_pipe_the_floor_below_sends_up_and_this_floor_does_not_draw_is_said_not_drawn():
    d = build([riser("1", "V-9", "vent", 300, 60, '2" UP'), riser("2", "S-1", "sanitary", 100, 100, '4" UP')])
    assert tags(d["2"]) == [] and "may turn below this slab" in why(d["2"], "V-9")


def test_two_plans_that_disagree_are_asked_and_the_answer_settles_it():
    rows = [riser("1", "S-1", "sanitary", 100, 100, '4" DN'), riser("2", "S-1", "sanitary", 100, 100, '4" UP')]
    d = build(rows)["2"]
    q = next(q for q in d["questions"] if q["id"].startswith("pass:"))
    assert not d["sleeves"] and "disagree" in q["why"]
    assert tags(build(rows, answers={q["id"]: "yes"})["2"]) == ["S-1"]
    no = build(rows, answers={q["id"]: "no"})["2"]
    assert not no["sleeves"] and "a person said" in why(no, "S-1") and not any(x["id"] == q["id"] for x in no["questions"])


def test_a_riser_that_steps_aside_on_the_floor_makes_one_hole():
    d = build([riser("1", "W-1", "hot water", 200, 100, '1" DHW UP'),
               riser("2", "W-1", "hot water", 200, 100, '1" DHW UP&DN', tag_at=(500.0, 300.0)), riser("2", "W-1", "hot water", 214, 100, '1" DHW UP&DN', tag_at=(500.0, 300.0))])["2"]
    s, = d["sleeves"]
    assert s["at_pt"][0] == pytest.approx(200 * PPI) and "steps aside" in why(d, "W-1")


def test_two_marks_with_one_note_and_nothing_below_are_asked():
    d = build([riser("1", "S-1", "sanitary", 100, 100, '4" UP'), riser("2", "W-1", "hot water", 200, 100, '1" DHW UP&DN', tag_at=(500.0, 300.0)),
               riser("2", "W-1", "hot water", 214, 100, '1" DHW UP&DN', tag_at=(500.0, 300.0))])["2"]
    assert "W-1" not in tags(d) and sum(1 for q in d["questions"] if q["id"].startswith("pass:")) == 2


def test_pipe_ends_without_a_tag_are_one_question_and_never_drawn_by_themselves():
    rows = [riser("2", "S-1", "sanitary", 100, 100, '4" UP&DN'), ends("2", (120, 130, "sanitary", {}), (180, 130, "vent", {}))]
    d = build(rows)["2"]
    q = next(q for q in d["questions"] if q["id"] == "ends:2")
    assert tags(d) == ["S-1"] and len(d["sleeves"]) == 1 and [c["service"] for c in q["choices"]] == ["sanitary", "vent"]
    one = build(rows, answers={"ends:2": [q["choices"][0]["id"]]})["2"]
    assert [s["service"] for s in one["sleeves"] if s["passes"]["status"] == "asked"] == ["sanitary"]
    assert len(build(rows, answers={"ends:2": "all"})["2"]["sleeves"]) == 3 and len(build(rows, answers={"ends:2": "none"})["2"]["sleeves"]) == 1


def test_a_floor_drain_goes_through_the_slab_it_stands_on():
    s, = build([ends("2", (120, 130, "drain", {"kind": "drain"}))])["2"]["sleeves"]
    assert s["passes"]["basis"] == "drain" and s["pipe_size"]["status"] == "to_confirm"


def test_a_row_of_pipes_with_one_note_does_not_name_its_pipes():
    row = dict(group_systems=["sanitary", "vent"], row_size=2, note_lines=['4" S UP&DN', '2" V UP&DN'], pipe_systems=[], tag_system=None, note_strokes=None)
    rows = [dict(riser("2", "R-1", None, 100 + 5 * i, 100, None), **row, row_index=i, system=None) for i in range(2)]
    d = build(rows)["2"]
    assert len(d["sleeves"]) == 2 and all(s["service"].startswith("one of ") and s["pipe_size"]["inches"] is None for s in d["sleeves"])
    assert any(q["id"] == "row_order" for q in d["questions"])
    named = build(rows, answers={"row_order": "yes"})["2"]
    assert [(s["service"], s["pipe_size"]["inches"]) for s in named["sleeves"]] == [("sanitary", 4.0), ("vent", 2.0)]


def test_a_sheet_that_could_not_be_lined_up_gives_no_place():
    r = riser("2", "S-1", "sanitary", 100, 100, '4" UP&DN', placement_refused="too few corners agree")
    d = build([dict(r, at_arch=None)])["2"]
    assert d["status"] == "refused" and not d["sleeves"] and "too few corners agree" in why(d, "S-1") and "too few corners agree" in d["reason"]


def test_a_line_up_whose_second_look_failed_is_not_used():
    rows = [riser("2", "S-1", "sanitary", 100, 100, '4" UP&DN')]
    d = build(rows, proofs={"P-102": [{"by": "room names", "ok": False, "text": "the room names stand 3'-0\" apart"}]})["2"]
    assert d["status"] == "refused" and not d["sleeves"] and "room names" in why(d, "S-1")


def test_without_the_plans_scale_nothing_is_placed():
    d = P.build_floors(plumbing=[riser("2", "S-1", "sanitary", 100, 100, '4" UP&DN')], structure=[], scales={})[0]
    assert d["status"] == "refused" and not d["sleeves"] and "scale" in d["reason"]


def test_two_tagged_pipes_far_apart_at_exactly_one_place_lay_two_floors_over_each_other():
    def rows(off):
        return [riser("1", "V-1", "vent", 100, 100, '3" UP'), riser("1", "V-2", "vent", 500, 180, '3" UP'),
                riser("2", "V-1", "vent", 100, 100, '3" UP&DN'), riser("2", "V-2", "vent", 500 + off, 180, '3" UP&DN')]
    assert [s["passes"]["basis"] for s in build(rows(0.0), structure=[])["2"]["sleeves"]] == ["both_floors"] * 2
    d = build(rows(3.0), structure=[])["2"]
    assert [s["passes"]["basis"] for s in d["sleeves"]] == ["up_dn_note"] * 2 and any("could not be laid" in n for n in d["notes"])


# ── the size of the pipe and of its hole ────────────────────────────────────

@pytest.mark.parametrize("line,want", [('4" UP&DN', (4.0, None, ("up", "down"))), ('1-1/2" DHW DN', (1.5, "hot water", ("down",))), ("- 3/4\" DCW UP", (0.75, "cold water", ("up",))),
                                       ("DN", (None, None, ("down",))), ('4" VTR', (4.0, None, ("up",)))])
def test_a_note_is_a_size_a_service_and_a_way(line, want):
    p = Z.parse_line(line)
    assert (p["inches"], p["service"], p["ways"]) == want


@pytest.mark.parametrize("line", ['?4" UP', '1?/2" DN', '7" UP', "SEE DWG UP", '4 5" DN'])
def test_a_note_that_is_not_read_whole_gives_no_size(line):
    p = Z.parse_line(line)
    assert p is None or p["inches"] is None


def test_plans_that_print_two_sizes_leave_the_size_to_confirm():
    s, = build([riser("1", "S-1", "sanitary", 100, 100, '3" UP'), riser("2", "S-1", "sanitary", 100, 100, '4" DN')])["2"]["sleeves"]
    assert s["pipe_size"]["inches"] is None and "different sizes" in s["pipe_size"]["why"] and s["hole"]["d_in"] is None and s["confirm"]


def test_the_size_is_the_one_that_crosses_this_slab():
    r = riser("2", "S-1", "sanitary", 100, 100, None)
    r["note_strokes"] = {"right": ['3" UP', '4" DN']}
    s, = build([riser("1", "S-1", "sanitary", 100, 100, '4" UP'), r])["2"]["sleeves"]
    assert s["pipe_size"]["inches"] == 4.0


def test_no_rule_no_hole_and_the_suggestion_is_the_apps_own():
    rows = [riser("2", "S-1", "sanitary", 100, 100, '4" UP&DN')]
    d = build(rows)["2"]
    q = next(q for q in d["questions"] if q["id"] == "hole_rule")
    assert d["sleeves"][0]["hole"]["d_in"] is None and "not the engineer's" in q["text"] and d["hole_rule"]["source"] == "none"
    picked = build(rows, rule={"add_in": 2.0, "by": "someone"})["2"]
    assert picked["sleeves"][0]["hole"]["d_in"] == 6.0 and picked["hole_rule"]["source"] == "user_choice"


def test_the_projects_own_note_is_the_rule_and_is_quoted():
    text = "9. PROVIDE FLOOR SLEEVES WITH AN INSIDE DIAMETER AT LEAST 1 INCH GREATER THAN THE OUTSIDE OF THE PIPE SERVED. 10. PAINT ALL PIPE."
    r = Z.rules_in(text, "P-001")
    assert len(r) == 1 and r[0]["add_in"] == 1.0 and r[0]["over"] == "outside" and "FLOOR SLEEVES" in r[0]["quote"]
    d = build([riser("2", "S-1", "sanitary", 100, 100, '4" UP&DN')], rules=r)["2"]
    assert d["hole_rule"]["sheet"] == "P-001" and d["sleeves"][0]["hole"] ["d_in"] == 6.0 and d["sleeves"][0]["hole"]["at_least_in"] == 5.5


@pytest.mark.parametrize("text", ["PROVIDE WALL SLEEVES 2 INCHES LARGER THAN THE PIPE DIAMETER.", "SLEEVES THROUGH FOUNDATION WALLS SHALL BE 2 INCHES LARGER THAN THE PIPE DIAMETER.",
                                  "PIPE HANGERS SHALL BE 2 INCHES LARGER THAN THE PIPE DIAMETER."])
def test_a_note_about_walls_or_hangers_is_no_rule_for_a_floor(text):
    assert Z.rules_in(text, "P-001") == []


def test_two_different_notes_give_no_rule():
    r = Z.rules_in("SLEEVES SHALL BE 1 INCH GREATER THAN THE OUTSIDE OF THE PIPE.", "P-1") + Z.rules_in("SLEEVES SHALL BE 2 INCHES GREATER THAN THE OUTSIDE OF THE PIPE.", "P-2")
    assert Z.rule_for(r)["source"] == "none" and "more than one" in Z.rule_for(r)["why"]


# ── dimensions ──────────────────────────────────────────────────────────────

def test_a_sleeve_is_dimensioned_to_the_nearest_line_both_ways():
    s, = build([riser("2", "S-1", "sanitary", 230.25, 251, '4" UP&DN')])["2"]["sleeves"]
    assert (s["dims"]["x"]["text"], s["dims"]["y"]["text"]) == ("2'-6 1/4\" right of 2", "1'-7\" above B")
    assert 0 < s["tolerance_in"] <= 2


@pytest.mark.parametrize("grids", [{}, {"S2": dict(GRID, status="not_proven", why="no figure agrees", lines=[])}])
def test_no_dimension_without_a_proven_grid_and_the_drawing_says_why(grids):
    d = build([riser("2", "S-1", "sanitary", 230, 251, '4" UP&DN')], grids=grids)["2"]
    assert d["sleeves"][0]["dims"] is None and d["sleeves"][0]["dims_why"] and "No dimensions" in d["reason"] and d["status"] == "partial"


def test_a_framing_plan_with_coordinates_gives_places_in_its_own_x_and_y():
    g = {"S2": {"status": "none_printed", "why": "no bubbles", "lines": [], "datum": {"at_pt": [10 * PPI, 300 * PPI], "columns": 9, "of": 10, "names": "centre", "y_up": True, "ppi": PPI}}}
    s, = build([riser("2", "S-1", "sanitary", 230, 251, '4" UP&DN')], grids=g)["2"]["sleeves"]
    assert (s["dims"]["x"]["text"], s["dims"]["y"]["text"]) == ("X 18'-4\"", "Y 4'-1\"")


# ── what is in the way ──────────────────────────────────────────────────────

def kinds(d):
    return {t["kind"]: t for t in d["trouble"]}


def test_a_hole_in_a_member_near_a_column_or_in_another_hole_is_numbered_trouble():
    st = columns("2") + [member("2", "shear_wall", 300, 100, 308, 200, tag="W1"), member("2", "beam", 500, 40, 512, 240, material="steel")]
    rows = [riser("2", "S-1", "sanitary", 304, 150, '4" UP&DN'), riser("2", "S-2", "sanitary", 506, 100, '4" UP&DN'), riser("2", "S-3", "sanitary", 30, 9, '4" UP&DN'),
            riser("2", "V-1", "vent", 560, 60, '3" UP&DN'), riser("2", "V-2", "vent", 562, 60, '3" UP&DN'), riser("2", "S-4", "sanitary", 350, 230, '4" UP&DN')]
    d = build(rows, structure=st)["2"]
    k, no = kinds(d), {s["tag"]: s["no"] for s in d["sleeves"]}
    assert k["wall"]["sleeve_nos"] == [no["S-1"]] and k["beam"]["sleeve_nos"] == [no["S-2"]] and k["near_column"]["sleeve_nos"] == [no["S-3"]]
    assert k["sleeve"]["sleeve_nos"] == sorted([no["V-1"], no["V-2"]])
    assert [t["no"] for t in d["trouble"]] == list(range(1, len(d["trouble"]) + 1))
    clear = next(s for s in d["sleeves"] if s["tag"] == "S-4")
    assert clear["trouble"] == [] and all(s["trouble"] for s in d["sleeves"] if s is not clear) and d["counts"]["trouble"] == 5


def test_a_hole_nearer_a_column_than_can_be_read_is_trouble_and_says_so():
    d = build([riser("2", "S-1", "sanitary", 12 + 2.05, 9, '4" UP&DN')])["2"]
    t = kinds(d)["column"]
    assert t["certain"] is False and "nearer than the drawings can be read" in t["text"]


# ── the whole drawing ───────────────────────────────────────────────────────

def building(seed=1, n=14):
    rng = random.Random(seed)
    rows = []
    for i in range(n):
        x, y, sv = rng.uniform(40, 600), rng.uniform(40, 250), rng.choice(["sanitary", "vent", "cold water"])
        for f, w in zip("123", ("UP", "UP&DN", "DN")):
            rows.append(riser(f, f"T-{i}", sv, x + rng.uniform(-.3, .3), y, f'{rng.choice([2, 3, 4])}" {w}'))
    return rows


def test_every_sheet_says_draft_and_nothing_says_approved():
    for d in build(building()).values():
        assert d["draft_label"] == "DRAFT FOR ENGINEER REVIEW"
        text = repr(d).lower()
        assert "for construction" not in text and "approved" not in text


def test_the_drawing_is_the_same_in_any_order_of_the_rows():
    rows = building()
    one = build(rows)
    random.Random(9).shuffle(rows)
    assert repr(build(rows)["2"]["sleeves"]) == repr(one["2"]["sleeves"])


def sleeve_rows(d, move=0.0):
    return [{"record_type": "sleeve", "floor": d["floor"]["key"], "system": {"cold water": "dcw"}.get(s["service"], s["service"]), "printed_size_in": 6.0, "a_sheet": {"page_id": d["frame"]["a_page_id"]},
             "footprint_arch": {"x": s["at_pt"][0] + move * PPI, "y": s["at_pt"][1]}, "sheet": {"sheet_number": "SL-1", "sheet_title": "SLEEVE PLAN"}, "registration": {"rms_in": 0.0}} for s in d["sleeves"]]


def test_the_jobs_own_sleeve_sheet_changes_nothing_in_the_drawing():
    rows, st = building(), [m for f in "123" for m in columns(f)]
    plain = build(rows, structure=st)
    answers = sleeve_rows(plain["2"], move=9.0)
    drawn = [member("2", "slab_opening", 100, 100, 130, 130, attrs={"source": "sleeve_sheet_redraw"})]
    titled = copy.deepcopy(member("2", "column", 300, 100, 340, 140))
    titled["s_sheet"]["sheet_title"] = "SECOND FLOOR SLEEVE PLAN"
    assert repr(build(rows + answers, structure=st + drawn + [titled])) == repr(plain)


def test_the_comparison_says_same_moved_missing_extra_and_another_size():
    d = build([riser("2", t, "sanitary", x, 120, '4" UP&DN') for t, x in (("S-1", 60), ("S-2", 160), ("S-3", 260), ("S-4", 360))], rule={"add_in": 2.0})["2"]
    before = copy.deepcopy(d)
    h = sleeve_rows(d)
    h[1]["footprint_arch"]["x"] += 10 * PPI
    h[2]["printed_size_in"] = 8.0
    h[3]["footprint_arch"]["x"] += 90 * PPI
    c = C.compare(d, h)
    assert (c["on_sheet"], c["same"], [m["no"] for m in c["moved"]], c["extra"], len(c["missing"])) == (4, [1, 3], [2], [4], 1)
    assert c["moved"][0]["by_in"] == 10.0 and c["wrong_size"] == [{"no": 3, "ours_in": 6.0, "sheet_in": 8.0}] and d == before
    assert C.compare(d, []) is None


def test_the_comparison_never_matches_another_service():
    d = build([riser("2", "S-1", "sanitary", 60, 120, '4" UP&DN')])["2"]
    h = sleeve_rows(d)
    h[0]["system"] = "sprinkler"
    c = C.compare(d, h)
    assert not c["same"] and c["extra"] == [1] and not c["missing"] and len(c["other_trades"]) == 1          # a hole of another trade is no pipe this drawing lost
    h[0]["system"] = "vent"
    c = C.compare(d, h)
    assert not c["same"] and not c["moved"] and c["extra"] == [1] and len(c["missing"]) == 1


# ── the sheets themselves ───────────────────────────────────────────────────

def test_room_names_prove_a_line_up_or_break_it():
    names = ["KITCHEN", "BATHROOM", "BEDROOM", "CLOSET", "LIVING", "FOYER", "LAUNDRY"]
    a = [(n, 100.0 + 170 * i, 300.0 + 40 * (i % 3)) for i, n in enumerate(names)]
    reg = {"dx": 0.0, "dy": 0.0, "scale": 1.0}
    assert P.words_agree(a, a, reg, PPI)["ok"] is True
    assert P.words_agree(a, [(n, x + 60, y) for n, x, y in a], reg, PPI)["ok"] is False
    assert P.words_agree(a[:2], a[:2], reg, PPI) is None


def test_a_plan_with_two_scales_takes_the_one_its_lined_up_sheet_prints_too():
    reg = {"usable": True, "scale": 1.0}
    got = {}
    P._by_lineup(got, [0.75, 1.5], [("A", reg)], {"A": [0.5625, 1.5]})
    assert got == {"A": 1.5}
    P._by_lineup(got, [0.75, 1.5], [("B", reg)], {"B": [0.75, 1.5]})
    P._by_lineup(got, [1.5], [("C", dict(reg, usable=False))], {})
    P._by_lineup(got, [1.5], [("D", dict(reg, scale=0.5))], {})
    assert got == {"A": 1.5, "D": 0.75}


@pytest.mark.parametrize("v,text", [(147.25, "12'-3 1/4\""), (0.1, "0'-0\""), (11.9, "1'-0\""), (30.5, "2'-6 1/2\"")])
def test_a_length_is_said_in_feet_and_inches(v, text):
    assert P.feet(v) == text


# ── a riser group: one tag, a circle for each pipe ──────────────────────────

def group(f, x, y, *pipes, note=(), tag="P-1"):
    """One circle for each service, 9 in apart, under one tag and one note."""
    return [dict(riser(f, tag, sv, x + 9 * i, y, None, tag_at=(x * PPI, 900.0)), tag_system=None, pipe_systems=[], riser_group=True, system=sv, row_index=i, row_size=len(pipes),
                 group_systems=list(pipes), note_strokes={"right": list(note)}, note_ocr={"right": "SAN UP VENT UP/DN"}) for i, sv in enumerate(pipes)]


def test_a_pipe_the_riser_list_below_does_not_hold_starts_on_this_floor():
    d = build(group("1", 100, 100, "sanitary", "cold water", note=['4" SAN UP', "CW UP"]) + group("2", 100, 100, "sanitary", "cold water", "vent", note=['4" SAN', "CW", '3" VENT']))["2"]
    assert [(s["service"], s["pipe_size"]["inches"]) for s in d["sleeves"]] == [("sanitary", 4.0), ("cold water", None)]
    assert "it starts on this floor" in d["not_placed"][0]["reason"] and d["not_placed"][0]["service"] == "vent" and not any(q["id"].startswith("pass:") for q in d["questions"])


def test_a_way_the_picture_reader_saw_for_the_group_is_not_taken_for_one_pipe():
    d = build(group("2", 100, 100, "sanitary", "vent", note=["?????", '3" VENT DN']))["2"]
    assert [s["service"] for s in d["sleeves"]] == ["vent"] and len([q for q in d["questions"] if q["id"].startswith("pass:")]) == 1


def test_every_floor_says_which_holes_were_not_looked_for():
    for d in build(group("1", 100, 100, "sanitary", note=['4" SAN UP']) + group("2", 100, 100, "sanitary", note=['4" SAN'])).values():
        said = " ".join(d["not_read"])
        assert all(w in said for w in ("Stud rails", "Ducts", "sprinkler", "toilets", "floor drain"))
