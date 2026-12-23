"""The clash list as a person reads it: one item for one place, a short list first, every place still there and counted."""
import copy
import random
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib import plan_clash as C  # noqa: E402
from lib import plan_clash_list as L  # noqa: E402
from lib import plan_clash_more as M  # noqa: E402

BOX = [[0, 0], [40, 0], [40, 400], [0, 400]]


def _item(n, kind="pipes_without_hole", status="within_tolerance", rank=2, marks=None, page="A3", floors=("2",), track="t", title=None, place=None, member=None, hits=None):
    marks = [[1000 + 90 * n, 500, 3.0]] if marks is None else marks
    crop = M.picture(page, "A-3", 1000 + 90 * n, 500, half=(100, 80), marks=marks, member=member or [], hits=hits or [])
    return M.item(kind=kind, key=(n, status, kind, page), track=track, floors=list(floors), sheets=[f"P-{n}"], title=title or f"Thing {n}", place=place or f"By room {n}",
                  story=[f"Said of {n}.", "Check on site."], status=status, rank=rank, crop=crop)


def _flat(items):
    return L.every_place(items)


# ---- one place, one item

def test_two_kinds_that_mark_the_same_pipe_are_one_item_and_say_both():
    a, b = _item(1, status="flag"), _item(1, kind="pipes_in_openings", title="Pipe in a duct opening")
    got = L.join_same_place([b, a])
    assert len(got) == 1 and got[0]["status"] == "flag" and got[0]["title"] == "Thing 1"
    also = [d["value"] for d in got[0]["detail"] if d["label"] == "Also at this place"]
    assert also and "Pipe in a duct opening" in also[0] and "Said of 1." in also[0]
    assert "Pipe in a duct opening" in got[0]["note"]


def test_the_milder_item_with_the_heavier_consequence_lends_its_rank():
    a, b = _item(1, status="flag", rank=2), _item(1, kind="exit_width", rank=0, title="A column narrows the hall")
    got = L.join_same_place([a, b])
    assert len(got) == 1 and got[0]["status"] == "flag" and got[0]["rank"] == 0


def test_other_floors_other_sheets_other_sets_and_other_pipes_stay_apart():
    a = _item(1, status="flag", floors=("2", "3"))
    for b in (_item(1, kind="k2", floors=("4",)), _item(1, kind="k2", floors=("3", "4")), _item(1, kind="k2", page="A4", floors=("2",)), _item(1, kind="k2", track="u"), _item(2, kind="k2")):
        assert len(L.join_same_place([a, b])) == 2
    assert len(L.join_same_place([a, _item(1, kind="k2", floors=("3",))])) == 1


def test_pipes_at_two_ends_of_one_wall_are_two_places_and_beside_each_other_one():
    a = _item(1, status="flag", member=BOX, marks=[[20, 30, 3]])
    far, near = _item(2, member=BOX, marks=[[20, 380, 3]]), _item(3, member=BOX, marks=[[20, 60, 3]])
    assert len(L.join_same_place([a, far])) == 2
    assert len(L.join_same_place([a, near])) == 1


def test_a_plan_wide_item_does_not_swallow_the_one_pipe_it_shares():
    wide = _item(0, status="flag", marks=[[100 * k, 50, 3] for k in range(12)])
    one = _item(1, kind="k2", marks=[[100, 50, 3]])
    assert len(L.join_same_place([wide, one])) == 2


def test_a_member_two_items_share_with_others_is_not_one_place():
    other = [[500, 0], [540, 0], [540, 400], [500, 400]]
    a, b = _item(1, status="flag", member=BOX, marks=[]), _item(2, member=BOX, marks=[])
    b["crop"]["members"] = [BOX, other]
    assert len(L.join_same_place([a, b])) == 2
    assert len(L.join_same_place([_item(1, marks=[]), _item(2, marks=[])])) == 2            # nothing marked: nothing shows that they are one


# ---- the same words twice

def test_the_same_words_twice_are_told_apart():
    two = L.tell_apart([_item(1, title="Drain", place="On the roof"), _item(4, title="Drain", place="On the roof")])
    assert "the left one" in two[0]["place"] and "the right one" in two[1]["place"]
    many = L.tell_apart([_item(n, title="Drain", place="On the roof") for n in (3, 1, 2)])
    assert ["number 3 of 3", "number 1 of 3", "number 2 of 3"] == [re.search(r"number \d of \d", i["place"]).group(0) for i in many]
    up = L.tell_apart([_item(1, title="Drain", place="R", marks=[[5, 900, 3]]), _item(1, title="Drain", place="R", marks=[[8, 100, 3]])])
    assert "the lower one" in up[0]["place"] and "the upper one" in up[1]["place"]
    assert [i["place"] for i in L.tell_apart([_item(1), _item(2)])] == [_item(1)["place"], _item(2)["place"]]


# ---- a short list

def test_a_short_list_is_left_as_it_is():
    items = [_item(n) for n in range(L.LINES_FIRST)]
    assert L.fold(items, C.floors_words) == items


def test_a_long_list_is_a_few_lines_that_hold_every_place():
    items = [_item(n, floors=("2", "3")) for n in range(11)] + [_item(n, kind="exit_width", rank=0, floors=("1",)) for n in range(11, 15)] + [_item(20, status="flag", rank=1, kind="vertical_through_beam")]
    got = C._order_items(items)
    assert len(got) == 3 and not [i for i in got if i.get("more")]
    assert [i["status"] for i in got] == ["flag", "within_tolerance", "within_tolerance"]
    assert got[1]["title"].startswith("4 places") and "way out" in got[1]["title"] and got[2]["title"].startswith("11 groups")
    assert got[2]["floors_text"] == "floors 2 and 3" and got[2]["place"] == "Floors 2 and 3."
    assert sorted(p["id"] for p in _flat(got)) == sorted(i["id"] for i in items)
    assert C._headline(got) == "1 place needs an engineer, 15 to check on site"
    assert all(p["crop"] and p["title"] and p["story"] for p in _flat(got))


def test_a_line_never_mixes_answers_or_sets():
    items = [_item(n, status="flag" if n % 2 else "within_tolerance", track="tu"[n % 3 == 0]) for n in range(60)]
    for i in C._order_items(items):
        assert {(p["status"], p["track"]) for p in i.get("places") or [i]} == {(i["status"], i["track"])}


def test_a_line_for_the_engineer_is_never_under_more_and_the_rest_goes_by_consequence():
    items = [_item(n, kind=f"other{n}", status="flag", rank=3) for n in range(15)] + [_item(30 + n, kind=f"o{n}", rank=n % 4) for n in range(8)]
    got = C._order_items(items)
    assert not [i for i in got if i["status"] == "flag" and i.get("more")]
    assert all(i.get("more") for i in got if i["status"] != "flag")
    got = C._order_items(items[:9] + items[15:])
    assert sorted(i["rank"] for i in got if i["status"] != "flag" and not i.get("more")) == [0, 0, 1]


def test_random_lists_lose_nothing_and_say_nothing_twice():
    """Both ways: every place put in is in the list, in the counts and in the workbook once, and nothing else is."""
    rnd = random.Random(5)
    kinds = ["pipes_without_hole", "exit_width", "pipes_in_open_floor", "vertical_in_concrete_wall", "vertical_through_beam", "holes_floor_to_floor", "big_openings",
             "openings_without_shaft", "unread_pipe_symbols", "structure_vs_architect", "pipes_in_openings", "something_new"]
    for trial in range(60):
        items = []
        for n in range(rnd.randint(1, 80)):
            st = rnd.choice(("flag", "within_tolerance", "plan_difference"))
            items.append(_item(n, kind=rnd.choice(kinds), status=st, rank=rnd.randint(0, 3), floors=[str(rnd.randint(1, 9))], track=rnd.choice("tu"),
                               title=rnd.choice(("Column drawn in another place", "Drain: no sleeve where it is drawn", "2 pipes drawn in a bathtub", "Pipe drawn inside a concrete wall")), place="By a room"))
        before = copy.deepcopy(items)
        got = C._order_items(items)
        assert items == before
        assert sorted(p["id"] for p in _flat(got)) == sorted(i["id"] for i in items), trial
        for t in {i["track"] for i in got}:
            mine = [i for i in got if i["track"] == t]
            assert sum(1 for i in mine if not i.get("more")) <= max(L.LINES_FIRST, sum(1 for i in mine if i["status"] == "flag")), trial
        where = [(p["track"], p["title"], p["place"], p["crop"]["page_id"]) for p in _flat(got)]
        assert len(where) == len(set(where)), trial
        ids = [i["id"] for i in got]
        assert len(ids) == len(set(ids)), trial
        numbers = sum(int(x) for x in re.findall(r"(\d+)(?= place| to check| where the two)", C._headline(got)))
        assert numbers == len(items), (trial, C._headline(got))


def test_the_workbook_lists_the_places_not_the_lines():
    import io
    from openpyxl import load_workbook
    items = C._order_items([_item(n, floors=("2", "3")) for n in range(14)])
    assert len(items) == 1
    wb = load_workbook(io.BytesIO(C.xlsx_bytes({"status": "ready", "summary": {}, "items": items, "inconsistencies": [], "not_checked": []}, project_name="x", generated="y")))
    rows = [r for r in wb["Problems to check"].iter_rows(values_only=True) if r[1] and str(r[1]).startswith("Thing ")]
    assert len(rows) == 14 and all(r[0] == "floors 2 and 3" for r in rows)


def test_the_words_of_the_lines_are_for_anybody():
    for title, story in L.SORTS.values():
        assert "{n}" in title
        assert not re.search(r"\b(clash|tolerance|registration|penetration|MEP|coordinat\w+|discrepan\w+|flagged)\b", title + story, re.I)


if __name__ == "__main__":
    import pytest
    sys.exit(pytest.main([__file__, "-q"]))
