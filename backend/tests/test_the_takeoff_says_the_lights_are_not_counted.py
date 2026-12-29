"""A set with ceiling plans says that its light fixtures and ceiling fans are not counted, and where they are."""
import pytest

from lib import plan_light_said as L
from lib import plan_takeoff_export as X
from lib import plan_takeoff_plain as PL


def page(number, title, fid="f1"):
    return {"sheet_number": number, "sheet_title": title, "file_id": fid}


def take(pages, sources=None, counted=()):
    return L.add(X.build([], [], {}), L.ceiling_plans(pages), sources or {}, counted)


def test_the_sheets_are_named_and_no_number_is_given():
    tk = take([page("A-401", "FIRST FLOOR REFLECTED CEILING PLAN"), page("A-402", "SECOND FLOOR RCP"), page("A-101", "FIRST FLOOR PLAN")])
    (ln,) = tk.refused
    want = "Light fixtures and ceiling fans are on the ceiling plans (A-401, A-402). The app does not count them yet: count them by hand"
    assert (ln.trade, ln.qty, ln.reason) == ("Light fixtures", None, want)
    p = PL.plain(tk)
    assert [n.what for n in p.not_checked] == [want] and not p.rows
    assert want in str(PL.summary(p)["left_out"])


def test_each_drawing_set_says_its_own():
    tk = take([page("A-401", "REFLECTED CEILING PLAN"), page("A-9", "LIGHTING PLAN", "f2")],
              {"f1": {"set_name": "the city-filed set"}, "f2": {"set_name": "Owner's set"}})
    assert sorted((ln.set_label, ln.sheets) for ln in tk.refused) == [("Owner's set", "A-9"), ("the city-filed set", "A-401")]


def test_many_sheets_are_not_all_listed():
    assert "(A-1, A-2, A-3, A-4 and 2 more)" in take([page(f"A-{i}", "CEILING PLAN") for i in range(1, 7)]).refused[0].reason


@pytest.mark.parametrize("title, is_one", [
    ("REFLECTED CEILING PLAN & DETAILS", True), ("LIGHTING AND POWER PLAN", True), ("TYPICAL FLOOR CEILING PLAN", True), ("Reflected Ceiling", True),
    ("LIGHTING SCHEDULE AND NOTES", False), ("REFLECTED CEILING DETAILS", False), ("STREET LIGHTING PLAN", False), ("FIRST FLOOR PLAN", False), ("", False), (None, False)])
def test_which_sheets_are_ceiling_plans(title, is_one):
    assert bool(L.ceiling_plans([page("A-1", title)])) == is_one


def test_with_none_or_with_stored_counts_nothing_is_added():
    base = X.build([], [], {})
    assert L.add(base, [], {}) is base
    assert take([page("A-1", "CEILING PLAN")], counted=[{"tag": "L1"}]).refused == []
