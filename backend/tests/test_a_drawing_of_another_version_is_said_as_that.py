"""A framing sheet that lies on the plan and is refused because the building behind it is not the plan's is not "out of place": the
clash list (its lines, its floors, its pages, its workbook) and the 3D name the sheet with that reason, in one sentence."""
import pytest

from lib import (plan_clash_concrete as X, plan_clash_floors as FL, plan_clash_pages as PG, plan_model3d as M3, plan_parts as PARTS,
                 plan_structure_vs_arch as SVA)

BEHIND = ("wall check: only 30% of the parts of the building drawn behind the structure agree with the plan's: that its walls stand in walls of the "
          "plan does not say that it is this building's framing, and no floor next to it says so")
ROOMS = ("wall check: the sheet draws no walls of the architect's behind its structure, and 2 of its walls, 14 ft (SW1), stand in the plan's rooms, in no "
         "wall of it: it may be another building's framing on the same lot and core, or of another plan of this one, and nothing on the two sheets says which")
PLACE = "wall check: the wall bodies and column bodies do not choose this offset over one +0in, -4in from it (1 ft stand only here, 1 ft only there)"
SAID = "may show another version of this floor"


def _row(refused, **more):
    return {"record_type": "structure", "track": "filed", "level": "ROOF", "element": "shear_wall", "tag": "SW1", "placement": "refused", "refused": refused,
            "polygon_a": None, "polygon_s": [[0, 0], [90, 0], [90, 15], [0, 15]], "attrs": {"material": "concrete"},
            "s_sheet": {"sheet_number": "S-9.00", "page_id": "s9"}, "a_sheet": {"sheet_number": "A-9.00", "page_id": "a9"},
            "registration": {"usable": False, "verdict": refused}, **more}


@pytest.mark.parametrize("why", [BEHIND, ROOMS])
def test_the_reason_is_whose_it_is_and_not_where(why):
    assert SAID in PARTS.whose_words(why) and "lined up" not in PARTS.whose_words(why)


@pytest.mark.parametrize("why", [PLACE, "registration not confident: margin 1.05 under 1.30", "", None])
def test_a_sheet_out_of_place_keeps_its_own_reason(why):
    assert PARTS.whose_words(why) is None


def test_the_line_of_the_sheet():
    line = X._plain_line("structure pair S-9.00 on A-9.00", "the pair is not shown to be one floor: the registration is not usable: " + BEHIND, None)
    assert line.startswith("Structural drawing S-9 on A-9 was not compared: ") and SAID in line and "lined up" not in line
    assert "could not be lined up" in X._plain_line("structure pair S-9.00 on A-9.00", "the registration is not usable: " + PLACE, None)


def test_the_page_of_the_sheet():
    assert SAID in PG.plain_reason(BEHIND)
    assert PG.plain_reason(PLACE) == PG.NOT_LINED_UP


def test_every_member_of_it_in_the_ledger():
    for why, there in ((BEHIND, True), (PLACE, False)):
        out = {"not_checked": []}
        SVA.close_ledger(out, [_row(why)], {})
        reason = out["ledger"][0]["reason"]
        assert (SAID in reason) is there and ("lined up" in reason) is not there


def _floor(why, said_as="refused"):
    return FL.floor_statuses(structure=[_row(why)], plumbing=[], sleeves=[], sleeve_sheets=[], coverage=[], not_checked=[], pair_refusals=[],
                             pages=[{"page_id": "p9", "sheet_number": "P-9", "sheet_title": "ROOF PLUMBING PLAN", "track": "filed"}],
                             reads=[{"track": "filed", "levels": ["ROOF"], "s_sheet": {"sheet_number": "S-9.00"}, "registration": {"usable": False, said_as: why}}])


@pytest.mark.parametrize("said_as", ["refused", "verdict"])          # a sheet of the reading itself, and a stored row (2026-12-26: only the row was heard)
def test_the_floor_says_it(said_as):
    roof = [f for f in _floor(BEHIND, said_as) if f["floor"] == "roof"][0]
    assert roof["status"] == FL.NOT_CHECKED and "S-9 is not compared: " in roof["text"] and SAID in roof["text"]
    assert "could not be lined up" in [f for f in _floor(PLACE, said_as) if f["floor"] == "roof"][0]["text"]


def test_a_building_that_cannot_be_drawn_names_it_too():
    why = M3.unfit_framing([_row(BEHIND), _row(BEHIND, tag="SW2"), _row(PLACE, s_sheet={"sheet_number": "S-8.00"})])
    assert len(why) == 1 and why[0].startswith("S-9.00: the structure of roof is not used, because ")
    got = M3.summary({"filed": {"status": "not_ready", "label": "Filed set", "reason": "fewer than two level marks are printed", "unfit": why}}, "p")
    assert got["status"] == "not_ready" and "fewer than two level marks are printed" in got["reason"] and SAID in got["reason"]
    assert M3.summary({"filed": {"status": "not_ready", "label": "Filed set", "reason": "fewer than two level marks are printed"}}, "p")["reason"] == "Filed set: fewer than two level marks are printed"


def test_drains_on_that_floor_are_not_told_that_no_concrete_was_read():
    import types
    from lib import plan_clash_symbols as Y
    ctx = types.SimpleNamespace(structure=[_row(BEHIND)])
    sheet, why = Y._refused_concrete(ctx, "filed", "a9", "roof")
    assert sheet == "S-9" and SAID in why
    assert Y._refused_concrete(types.SimpleNamespace(structure=[_row(PLACE)]), "filed", "a9", "roof")[1] == "it could not be lined up with the architect's plan"
    for other in (_row(BEHIND, track="post_co"), _row(BEHIND, level="FLOOR_2"), _row(None, polygon_a=[[0, 0], [9, 0], [9, 9]])):
        assert Y._refused_concrete(types.SimpleNamespace(structure=[other]), "filed", "a9", "roof") is None
