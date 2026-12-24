"""One column or wall drawn on two sheets is one line, measured in inches against the line-up error of those two sheets."""
import itertools

import pytest

from lib import plan_clash as C, plan_clash_concrete as X, plan_structure_vs_arch as V

A = {"page_id": "a5", "sheet_number": "A-105", "sheet_title": "5TH FLOOR PLAN"}


def member(x, y, w, h, redraw, *, elem="column", ppi=1.125, max_in=0.75, level="FLOOR_5"):
    x, y, w, h = (v * ppi for v in (x, y, w, h))
    return {"track": "t", "level": "5" if redraw else level, "element": elem, "tag": None, "a_sheet": A, "registration": {"max_in": max_in},
            "polygon_a": [[x, y], [x + w, y], [x + w, y + h], [x, y + h]], "attrs": {"material": "concrete", "drawn_as": "at_level", **({"source": X.REDRAW_SOURCE} if redraw else {})}}


def rows(members, ppi=1.125, labels=None):
    return X.structure_differences(members, {"a5": ppi}, {}, *([labels] if labels else []))


def line(rs):
    return [(r["plain"], r.get("action")) for r in X.merge_inconsistencies(rs, C.floors_words)]


@pytest.mark.parametrize("ppi, size, off", itertools.product([0.75, 1.125, 1.5], [8, 12, 24, 40], [1.2, 3, 7, 11]))
def test_a_member_shifted_between_two_sheets_is_one_line_judged_by_the_distance_alone(ppi, size, off):
    got = rows([member(100, 100, size, size, False, ppi=ppi), member(100 + off, 100, size, size, True, ppi=ppi)], ppi)
    err = 1.5 * V.REG_PT_PER_IN / ppi
    assert len(got) == 1 and got[0]["within"] == (off <= err) and got[0]["off_in"] == pytest.approx(off, abs=0.06)
    ((plain, action),) = line(got)
    assert action == ("Check on site." if off <= err else "Ask the engineer which drawing is right.")
    assert "engineer" not in plain and "%" not in plain and ("structural plan" in plain and "sleeve drawing" in plain)


@pytest.mark.parametrize("grow", [2, 8, 20])
def test_a_member_of_another_size_says_both_sizes(grow):
    (r,) = rows([member(100, 100, 12, 12, False), member(100, 100, 12, 12 + 2 * grow, True)])
    assert r["how"] == "size" and "12 x 12 in" in line([r])[0][0] and f"12 x {12 + 2 * grow} in" in line([r])[0][0]


def test_columns_in_a_row_are_each_paired_with_their_own():
    real = [member(100 + 30 * i, 100, 12, 12, False) for i in range(5)]
    got = rows(real + [member(107 + 30 * i, 100, 12, 12, True) for i in range(5)])
    assert len(got) == 5 and all(r["off_in"] == pytest.approx(7) for r in got)


def test_a_member_on_one_sheet_only_stays_a_line_and_says_which_sheet():
    for only in (False, True):
        got = rows([member(100, 100, 12, 12, only), member(900, 100, 12, 12, False), member(900, 100, 12, 12, True)])
        assert len(got) == 1 and got[0]["how"] == "missing" and not got[0]["within"]
        assert ("is on the sleeve drawing and not on the structural plan" if only else "is on the structural plan and not on the sleeve drawing") in line(got)[0][0]


def test_every_line_names_its_place():
    two = [member(100, 100, 12, 12, False), member(107, 100, 12, 12, True)]
    assert "ft across and" in line(rows(two))[0][0] and "A-105" in line(rows(two))[0][0]
    near = {"a5": [{"text": "LAUNDRY ROOM", "x": 130, "y": 130}]}
    assert "by laundry room" in line(rows(two, labels=near))[0][0].lower()


def test_a_wall_in_pieces_is_the_same_wall_and_a_longer_one_is_not():
    pieces = [member(100 + 20 * i, 100, 20, 8, False, elem="shear_wall") for i in range(4)]
    assert rows(pieces + [member(100, 100, 80, 8, True, elem="shear_wall")]) == []
    (r,) = rows(pieces + [member(100, 100, 120, 8, True, elem="shear_wall")])
    assert r["how"] == "partly"
    assert not r["within"] and r["off_in"] >= 20


def test_the_screen_adds_no_sentence_of_its_own():
    from pathlib import Path
    root = Path(__file__).resolve().parents[2] / "frontend"
    src = (root / "app" / "projects" / "[id]" / "plan-tools.jsx").read_text(encoding="utf-8")
    assert "plain(r.plain)} Ask" not in src and "r.action" in src
