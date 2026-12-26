"""A FLOOR'S COLUMNS ARE COUNTED ONCE. Two readers count them: by the marks of the set's column schedule, and by laying the
structural plan on the architect's. Where the schedule was read its count is the Structure trade's only one; the concrete figures of
a floor stand only while the two agree, and are exact only while that floor is proven whole. Invented rows only."""
from __future__ import annotations

import pytest

from lib import plan_column_certificate as CERT
from lib import plan_columns_by_mark as CM
from lib import plan_structure_vs_arch as V
from lib import plan_takeoff_export as TX
from lib import plan_takeoff_plain as PL
from lib import plan_takeoff_trades as T
from tests import test_column_entities as E


def read(count, exact=True, by_mark=True):
    rows, S = E.two()                                                    # two columns on the architect's plan and on the structural one
    S = [dict(s, level="FLOOR_2", attrs=dict(s.get("attrs") or {}, system="concrete_column", drawn_as="at_level")) for s in S]
    t = dict(E.tr())
    if by_mark:
        f = {"count": count, "sheet": "S-102", "by_size": {"12X24": count} if count else {}, "named": [],
             "certificate": [CERT.proof(p, exact or p != CERT.NOTHING_LEFT_OUT, "seen" if exact else "1 outline not counted")
                             for p in CERT.PROOFS]}
        t["columns_by_mark"] = {"schedule_sheets": ["S-301"], "schedule_levels": {"FLOOR_2": ["C1"]}, "floors": {"FLOOR_2": f}}
    r = E.build(wall_rows=rows, structure_rows=S + [t])
    return r, PL.plain(TX.Takeoff([], [], r, None))


def structure(r):
    return [(l.item, l.qty) for l in r.lines if l.trade == T.STRUCTURE and l.basis == "Count"]


def concrete(p):
    return [x for x in p.rows if x.trade == "Concrete" and "olumns" in x.what]


def test_the_count_by_the_schedules_marks_is_the_structure_trades_only_one():
    r, p = read(2)
    assert structure(r) == [("Concrete column 12x24", 2.0)]
    assert concrete(p) and all(x.checked for x in concrete(p)), [x.checked_text for x in concrete(p)]


def test_with_no_schedule_the_columns_laid_on_the_architects_plan_are_the_count():
    r, _p = read(None, by_mark=False)
    assert structure(r) == [("Columns", 2.0)]


@pytest.mark.parametrize("count, exact", [(3, True), (1, True), (3, False)])
def test_two_different_counts_give_no_concrete_figure_and_both_numbers_are_said(count, exact):
    r, _p = read(count, exact)
    assert not E.count_lines(r) and not any(l.trade == T.CONCRETE for l in r.lines)
    why = next(l.reason for l in r.refused if l.trade == T.CONCRETE and l.item.startswith("Columns 12"))
    assert "differ" in why and f"{count} column" in why and "2 laid on this plan" in why
    assert sum(q for _i, q in structure(r)) == count


@pytest.mark.parametrize("count", [2, 1])
def test_a_floor_not_proven_whole_makes_the_concrete_figures_at_least(count):
    _r, p = read(count, exact=False)
    rows = concrete(p)
    assert rows and all(x.minimum and "not proven whole" in x.minimum_why for x in rows), [x.checked_text for x in rows]


def drawn(mark="C1", views=None):
    """One column by mark laid over the outline another reader made of it."""
    box = [[100, 100], [118, 100], [118, 136], [100, 136]]
    outline = {"element": "column", "polygon": box, "tag": None, "evidence": {},
               "attrs": {"system": "concrete_column", "material": "concrete", "drawn_as": "at_level", "thickness_in": 12.0, "length_in": 24.0}}
    page = {"page_id": "s", "sheet_number": "S-1", "page_number": 1}
    colset = {"sheets": {("s", "S-1", 1): {"views": views, "columns": [
        {"mark": mark, "printed": mark, "polygon": box, "shape": "rect", "by": "inside", "drawn_in": [12.0, 24.0], "view": 0}]}},
        "schedule": {"sheets": ["S-301"], "levels": ["FLOOR_2"], "cells": {"C1": {"FLOOR_2": ("rect", 12.0, 24.0)}}, "gaps": [], "marks": ["C1"]}}
    (e,) = CM.merge([outline], colset, page)
    return e, outline, colset


def test_an_outline_whose_mark_the_floor_contradicts_still_stands_in_the_way_and_in_no_count():
    e, outline, colset = drawn("C9")                                     # the schedule has no C9
    assert CM.for_floor(e, e["attrs"], colset, "FLOOR_2") is None and CM.outline_on(e, "FLOOR_2") is outline
    row = {"record_type": "structure", "track": "filed", "level": "FLOOR_2", "element": "column", "placement": "placed",
           "s_sheet": {"sheet_number": "S-1"}, "attrs": outline["attrs"], "polygon_s": outline["polygon"]}
    track = {"record_type": "structure_track", "track": "filed", "columns_by_mark": {
        "schedule_sheets": ["S-301"], "floors": {"FLOOR_2": {"count": 2, "sheet": "S-1", "by_size": {"12X24": 2}, "named": []}}}}
    assert sum(l.qty for l in T.column_lines([row, track]).lines) == 2


def test_an_outline_on_another_floors_drawing_of_the_sheet_stands_on_that_floor_only():
    e, outline, _colset = drawn("C9", views={"FLOOR_2": 0, "FLOOR_3": 1})
    assert CM.outline_on(e, "FLOOR_2") is outline and CM.outline_on(e, "FLOOR_3") is None


def test_a_column_by_mark_still_gives_the_scale_of_its_sheet():
    e, _outline, colset = drawn()
    assert CM.for_floor(e, e["attrs"], colset, "FLOOR_2")["size"] == "12X24"
    assert V.member_ppi([{"polygon_a": e["polygon"], "attrs": e["attrs"]}] * 2) == pytest.approx(1.5)
