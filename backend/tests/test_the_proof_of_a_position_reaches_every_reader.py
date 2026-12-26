"""Whether a sheet's position is proven must arrive at everything that rests on it: the rows, the clash list, the 3D model,
the sleeves, the borrowed scale. Each test here fails when one wire is cut. Generated data only."""
from __future__ import annotations

import copy
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib import plan_align as AL  # noqa: E402
from lib import plan_clash as C  # noqa: E402
from lib import plan_glyph_pass as GP  # noqa: E402
from lib import plan_model3d as M  # noqa: E402
from lib import plan_page as PP  # noqa: E402
from lib import plan_scale as SCALE  # noqa: E402
from lib import plan_sheet as PS  # noqa: E402
from lib import plan_sleeves as SL  # noqa: E402
from lib import plan_stacks as SK  # noqa: E402
from lib import plan_structural as ST  # noqa: E402
from lib import plan_takeoff_trades as TT  # noqa: E402
from lib import plan_wall_legend as WL  # noqa: E402
from tests import test_clash_pairs_runs_sensitivity as T  # noqa: E402
from tests import test_plan_model3d as M3  # noqa: E402
from tests import test_plan_sleeves as TS  # noqa: E402
from tests.test_a_concrete_frame_is_read_from_its_own_geometry import FakePage, Typical, column_at  # noqa: E402
from tests.test_every_sheet_laid_over_another_is_checked import WORDS, _pdf  # noqa: E402

CENSUS = {"usable": True, "dx": 10.0, "dy": -5.0, "anchors": 300, "best_peak_anchors": 300, "second_peak_anchors": 60, "margin": 5.0,
          "corners_arch": 900, "corners_other": 800, "anchor_fraction": 0.37, "rms_in": 0.4, "max_in": 0.9, "refused": None}
UNSURE = dict(CENSUS, independently_confirmed=False, confirmation="thin evidence")
#: every sheet pair comes back placed and not proven
unproven = patch.object(AL, "_checked", lambda old, a, o, *_floors: dict(old, independently_confirmed=False, confirmation="thin evidence"))
rule = {"register_offset": lambda *a, **k: dict(CENSUS), "register": lambda *a, **k: dict(CENSUS)}


# ── the plumbing rows ──────────────────────────────────────────────────────

def test_a_plumbing_row_carries_that_its_position_is_not_proven():
    view = SK._reg_view(UNSURE, True, [])
    assert "not proven" in C._floors_problem(view) and "not proven" in M.floors_problem(view)
    assert not TT.registration_ok(view)[0]
    sure = SK._reg_view(dict(UNSURE, independently_confirmed=True), True, [])
    assert C._floors_problem(sure) is None and M.floors_problem(sure) is None and TT.registration_ok(sure)[0]


# ── the structural rows ────────────────────────────────────────────────────

def _track(checks, neighbours):
    """run_track over two floors whose own wall checks answer `checks`; `neighbours`: floor index -> its second answer."""
    pages = Typical._pages(["4TH FLOOR FRAMING PLAN", "5TH FLOOR FRAMING PLAN"], ["PROPOSED 4TH FLOOR PLAN", "PROPOSED 5TH FLOOR PLAN"], s0=3, a0=4)
    page = FakePage(column_at(100, 100))
    floor = {"n": -1}

    def check(els, asheet, rg):
        if asheet.get("neighbour"):
            return neighbours[asheet["neighbour"]["i"]]
        floor["n"] += 1
        return checks[floor["n"]]
    with patch.object(ST.PS, "load_sheet", lambda *a, **k: {"att": [], "segs": [], "corners": []}), \
            patch.object(ST, "register_pair", lambda *a, **k: dict(CENSUS)), patch.object(ST, "wall_check", check), \
            patch.object(ST, "neighbour_position", lambda i, *a: {"i": i} if i in neighbours else None), \
            patch("lib.plan_structural_concrete.underlay_sheet", return_value=None), \
            patch("lib.plan_structural_concrete.dark_ink_points", return_value=[]):
        got = ST.run_track(pages, lambda p: page, track="filed")
    return {lv: [r for r in got["rows"] if r["level"] == lv] for lv in ("FLOOR_4", "FLOOR_5")}


OPEN = {"wall_share_best": 0.26, "wall_share_second": 0.27, "wall_length_pt": 100.0, "ok": False, "unresolved": [[4, 0, 1, 1]], "why": "even"}
HELD = dict(OPEN, ok=True, why=None, unresolved=[], witness=AL.NEIGHBOUR, witness_text="the next floor's walls stand in its plan")


def test_the_next_floors_proof_reaches_the_rows_of_that_sheet_and_of_no_other():
    got = _track([OPEN, OPEN], {0: HELD})
    assert got["FLOOR_4"] and got["FLOOR_5"]
    for r in got["FLOOR_4"]:
        assert r["registration"]["usable"] and r["registration"]["witness"] == AL.NEIGHBOUR
        assert "next floor" in r["registration"]["witness_text"]
        assert "through the next floor" in AL.position_basis(r["registration"])
    assert not any(r["registration"]["usable"] or r["registration"].get("witness") for r in got["FLOOR_5"])
    got = _track([OPEN, OPEN], {1: HELD})
    assert not any(r["registration"]["usable"] for r in got["FLOOR_4"]) and all(r["registration"]["usable"] for r in got["FLOOR_5"])


# ── the walls handed on, and the legend they were read with ────────────────

def test_walls_read_with_another_legend_are_not_these_walls(tmp_path):
    f = _pdf(tmp_path / "a.pdf", WORDS)
    ST._BODIES.clear()
    one = {"walls": [{"pieces": [(0.0, 0.0, 10.0, 2.0)]}], "columns": []}
    ST.keep_bodies(PP.PlanPage(f, 1), {"set_legend": 6.0}, one)
    read = []
    with patch("lib.plan_walls.floor_walls", lambda *a, **k: read.append(k) or copy.deepcopy(one)):
        with patch.object(GP, "_set_legend_kwargs", lambda *a: {"set_legend": 6.0}):
            ST.arch_bodies(PP.PlanPage(f, 1))
        assert read == []
        with patch.object(GP, "_set_legend_kwargs", lambda *a: {"set_legend": 12.0}):
            ST.arch_bodies(PP.PlanPage(f, 1))
        assert read and read[0]["set_legend"] == 12.0


def test_the_structure_step_reads_walls_with_the_legend_the_walls_step_used():
    """A type "AS PER STRUCTURAL" takes the structural plan's thickness for the walls; the check of a structural sheet must
    look for the same walls."""
    seen, page = [], FakePage(column_at(100, 100))

    class E:
        per_structural, thick_in, thick_from, layer_why, tag = True, None, None, None, "W1"
    pages = Typical._pages(["4TH FLOOR FRAMING PLAN"], ["PROPOSED 4TH FLOOR PLAN"], s0=3, a0=4)
    with patch.object(WL, "read_set", lambda *a: [(E(), pages[0])]), patch.object(WL, "structural_thickness", lambda *a, **k: (10.0, "S-103", [])), \
            patch.object(ST.PS, "load_sheet", lambda *a, **k: {"att": [], "segs": [], "corners": []}), \
            patch.object(ST, "register_pair", lambda *a, **k: dict(CENSUS)), patch.object(ST, "wall_check", lambda *a: HELD), \
            patch.object(ST, "arch_bodies", lambda pg, legend=(), title="": seen.append([e.thick_in for e, _p in legend]) or {"why": "x"}), \
            patch("lib.plan_structural_concrete.underlay_sheet", return_value=None), \
            patch("lib.plan_structural_concrete.dark_ink_points", return_value=[]):
        ST.run_track(pages, lambda p: page, track="filed")
    assert seen == [[10.0]]


# ── readers that only shift ────────────────────────────────────────────────

def test_no_scale_is_borrowed_over_an_unproven_position():
    f = {"a_sheet": "A-101", "m_sheet": "M-101", "data": {"x": 1}, "mech_data": {"x": 1}, "arch_p": {}, "mech_p": {"page_id": "m"}}
    asked = []

    def borrow(m, ms, a, as_, reg, *pts):
        asked.append(reg)
        return None, {"status": "borrowed" if reg.get("usable") else "refused", "why": reg.get("refused")}
    with unproven, patch.multiple(PS, matched_anchors=lambda *a: ([], []), **rule), patch.object(SCALE, "borrow", borrow), \
            patch.object(SCALE, "read_sheet", lambda pg: None):
        got = GP.mech_scale(f, lambda p: None, {})
    assert got["status"] == "refused" and "not proven" in got["why"] and len(asked) == 1


def test_a_mechanical_partner_on_an_unproven_position_is_no_partner():
    with unproven, patch.multiple(PS, load_sheet=lambda pg: {}, **rule), patch.object(AL, "describe", lambda sh, pg, row=None: sh):
        got = GP._partner_registration({"data": {}, "mech_p": {}}, lambda p: None)
    assert not got["usable"] and "not proven" in got["refused"]


@pytest.mark.parametrize("proven", [True, False])
def test_a_sleeve_is_placed_only_on_a_proven_position(proven):
    """The whole reader over one sleeve sheet."""
    pages = [{"page_id": "a", "sheet_number": "A-102", "sheet_title": "SECOND FLOOR PLAN"},
             {"page_id": "s", "sheet_number": "SL-102", "sheet_title": "SECOND FLOOR SLEEVE PLAN"}]
    page = TS.sheet()
    page.close = lambda: None
    with patch.object(AL, "_checked", lambda old, a, o, *_floors: dict(old, independently_confirmed=proven, confirmation="thin evidence")), \
            patch.multiple(PS, load_sheet=lambda pg: {"segs": [], "corners": []}, **rule), \
            patch.object(AL, "describe", lambda sh, pg, row=None: sh), patch.object(SL, "page_scale", lambda pg: (1.5, "printed")), \
            patch.object(SL, "is_sleeve_sheet", lambda *a: (True, "")):
        got = SL.read_sleeve_sheets([("t", pages)], lambda p: page)
    assert got["sleeves"], got["sheets"]
    placed = [r for r in got["sleeves"] if r["footprint_arch"] is not None]
    assert bool(placed) is proven
    assert proven or all("not proven" in r["placement_refused"] for r in got["sleeves"])


# ── the 3D model ───────────────────────────────────────────────────────────

def _storeys(**kw):
    out = []
    for r in M3.REGS:
        out.append(dict(r, model_version=M.MODEL_VERSION))
    out[1].update(kw)
    return out


def test_the_model_says_which_storey_is_not_proven():
    sentence = "do not measure between these floors"
    sure = " ".join(M3.build(regs=_storeys())["typical"])
    assert sentence not in sure and "read the plans again" not in sure
    unsure = " ".join(M3.build(regs=_storeys(position_not_proven="not proven"))["typical"])
    assert sentence in unsure and _storeys()[1]["sheet_number"] in unsure


def test_a_storey_stored_before_the_proof_is_said_to_be_so():
    old = _storeys()
    old[1].pop("model_version")
    got = " ".join(M3.build(regs=old)["typical"])
    assert "before that position was proven" in got and "read the plans again" in got


def test_the_lowest_plan_is_not_laid_on_anything():
    page = {"page_id": "b", "sheet_number": "A-101", "level": "FLOOR_1"}
    row = M._reg_row("t", page, page, True, usable=True, dx=0.0, dy=0.0, project_id="p", company_id="c")
    assert "position_not_proven" not in row and M.position_sentences([row]) == []


def test_the_lowest_plans_drawing_is_read_once_for_all_floors():
    """What was read of the plan everything is laid on is kept; what was read of the laid sheet is not."""
    base, up = {"_features": {1: 1}}, {"_features": {1: 1}}
    with unproven:
        AL.checked_shift(base, up, census=rule["register"], keep_arch=True)
    assert "_features" in base and "_features" not in up
    with unproven:
        AL.checked_shift(base, up, census=rule["register"])
    assert "_features" not in base


# ── rows stored before the proof was asked for ─────────────────────────────

def test_a_list_from_before_the_proof_is_not_shown_as_current():
    old = [{"record_type": "clash_summary", "emit_version": 1, "summary": {"flags": 0}}]
    got = C.route_payload(old)
    assert got["status"] == "not_ready" and "run again" in got["reason"]


def test_a_row_that_records_no_proof_is_never_taken_for_proven():
    old = SK._reg_view(CENSUS, True, [])
    assert "independently_confirmed" not in old
    for why in (AL.not_proven(old), C._floors_problem(old), M.floors_problem(old)):
        assert why == AL.PROOF_NOT_RECORDED and "run the pass again" in why
    # the trade takeoff counts pieces on the row's own sheet and keeps its older floor for such rows - and says it
    assert TT.registration_ok(old)[0] and AL.PROOF_NOT_RECORDED in TT._reg_text(old)
    assert AL.PROOF_NOT_RECORDED not in TT._reg_text(dict(old, independently_confirmed=True))


# ── what a result says of its proof ────────────────────────────────────────

@pytest.mark.parametrize("reg,said", [
    (dict(CENSUS, independently_confirmed=True), "a second reading of both drawings"),
    (dict(CENSUS, proven_by="evidence", evidence={"kinds": ["columns", "walls"]}), "columns and walls agree"),
    (dict(CENSUS, wall_share_best=0.7, wall_share_second=0.2, wall_check=True, wall_check_kind="wall bodies and column bodies"),
     "the structure's walls and columns standing in the architect's"),
    (dict(CENSUS, wall_share_best=0.26, wall_share_second=0.27, wall_check=True, witness=AL.NEIGHBOUR, witness_text="its walls"),
     "through the next floor"),
    (UNSURE, "not proven")])
def test_a_result_names_the_reading_that_proves_its_position_and_never_the_floor(reg, said):
    text = AL.position_basis(reg)
    assert said in text and "both printed titles name" in text and "no drawing check tells one floor from another" in text


def test_the_clash_list_says_what_proved_each_of_its_two_pairs():
    proven = dict(T.GOOD, independently_confirmed=True)
    got = C.check_gated(T.srows(reg=proven), T.plumbing(reg=proven), T.pages())
    basis = (got["flags"] + got["within_tolerance"])[0]["pair_basis"]
    assert "structure's" in basis["s_basis"] and "second reading of both drawings" in basis["p_basis"]
    assert "no independent drawing check exists" not in basis["p_basis"]


def test_an_item_carries_what_it_is_based_on_as_a_sentence():
    """The screen prints it as it comes: a record of parts read "[object Object]"."""
    proven = dict(T.GOOD, independently_confirmed=True, structure_told={"says": ["2 of 9 columns stand in none"]}, remarks=["2 of 9 columns stand in none", "it is odd"])
    got = C.check_gated(T.srows(reg=proven), T.plumbing(reg=proven), T.pages())
    for it in got["flags"] + got["within_tolerance"]:
        said = C.item_view(it)["pair_basis"]
        assert isinstance(said, str) and said.startswith("The floor is the one the printed titles name. ") and said.endswith("."), said
        assert "a second reading of both drawings" in said and "structure's" in said and " on A-" in said, said
        assert "it is odd" in said and "2 of 9" not in said, said                        # the count has its own line in the list
    old = {"level": "FLOOR_4", "s": "S-1", "p": ["P-1"], "s_basis": "proven one way", "p_basis": "proven another"}
    assert C.basis_words(old) == "S-1: proven one way. P-1: proven another."
    assert C.basis_words(None) == "" and C.basis_words("wall by wall") == "wall by wall"


# ── why a sheet has no partner ─────────────────────────────────────────────

def _plan(num, title):
    return {"sheet_number": num, "sheet_title": title, "page_id": num}


def test_a_floor_the_architect_draws_with_others_is_read_on_their_plan_for_itself():
    """One plan titled for floors 4, 5 and 6 is the plan of each of them (ruling 2026-12-17)."""
    arch = [_plan("A-104.00", "PROPOSED 3RD FLOOR PLAN"), _plan("A-105.00", "PROPOSED 4TH, 5TH, 6TH FLOOR PLAN"),
            _plan("A-120.00", "PARTIAL 9TH FLOOR PLAN")]
    got = SK.pair_by_title_level([_plan("P-104.00", "4TH FLOOR PLUMBING PLAN"), _plan("P-103.00", "3RD FLOOR PLUMBING PLAN")], arch)
    assert [(p["sheet_number"], a["sheet_number"], got["floors"][(id(p), id(a))]) for p, a, _o in got["pairs"]] == [
        ("P-104.00", "A-105.00", ["FLOOR_4"]), ("P-103.00", "A-104.00", ["FLOOR_3"])]
    got = SK.pair_by_title_level([_plan("P-104.00", "7TH FLOOR PLUMBING PLAN")], arch)
    why = {p["sheet_number"]: w for p, w in got["refused"]}["P-104.00"]
    assert "no architectural plan that could be used is titled for floor 7" in why       # the words the joined tree shows a person
    assert "9TH" not in why and "A-120" not in why          # a sheet of another floor is no part of this reason


def test_the_trade_takeoff_reads_a_sheet_placed_by_the_drawings():
    """Such a row has no corner count to compare; the kinds of evidence that placed it are what it is judged by."""
    row = {"usable": True, "proven_by": "evidence", "anchors": 90, "margin": None, "anchor_fraction": None}
    assert TT.registration_ok(dict(row, evidence={"kinds": ["columns", "walls"]}))[0]
    ok, why = TT.registration_ok(dict(row, evidence={"kinds": ["columns", "corners"]}))
    assert not ok and why
