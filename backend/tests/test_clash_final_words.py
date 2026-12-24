"""Every sentence a reader sees is plain and true: one name for one place, no program error, no sentence a place contradicts."""
import itertools
import re
from datetime import datetime, timezone

import pytest

from lib import plan_clash as C, plan_clash_list as L
from tests.test_clash_list_joined import _item


@pytest.mark.parametrize("far, across, count", itertools.product([30, 200, 900], [True, False], [2, 3, 5]))
def test_far_places_with_one_name_are_told_apart_whatever_their_titles(far, across, count):
    its = [_item(n, title=f"Kind {n}", place="By the kitchen.", marks=[[100 + far * n, 50, 3] if across else [100, 50 + far * n, 3]]) for n in range(count)]
    got = [i["place"] for i in L.tell_apart(its)]
    assert len(set(got)) == count and all(p.startswith("By the kitchen. Floor 2 (") for p in got)


def test_two_lines_at_one_spot_keep_one_name():
    its = [_item(n, title=f"Kind {n}", place="By the kitchen.", marks=[[100 + 5 * n, 50, 3]]) for n in range(2)]
    assert {i["place"] for i in L.tell_apart(its)} == {"By the kitchen. Floor 2."}
    far = L.tell_apart(its + [_item(3, title="Kind 0", place="By the kitchen.", marks=[[500, 50, 3]])])
    assert "left place" in far[0]["place"] and far[0]["place"] == far[1]["place"] and "right place" in far[2]["place"]


def test_the_heading_of_holes_that_do_not_line_up_is_true_of_a_small_shift_too():
    assert "cannot" not in L.SORTS["line_up"][1]


@pytest.mark.parametrize("err", ["BrokenProcessPool: A process in the process pool was terminated abruptly", "KeyError: 'left_out'", "ValueError: no detail", "TimeoutError: 900", "concurrent.futures.process.BrokenProcessPool: x", ""])
def test_a_program_error_is_not_shown_to_a_reader(err):
    row = C.failure_row(err, project_id="p", company_id=None, now=datetime.now(timezone.utc))
    said = C.route_payload([row])["reason"]
    assert not re.search(r"Error|Pool|process|left_out|900", said) and "stopped before it was finished" in said


def test_a_sentence_the_app_wrote_stays():
    said = C.route_payload([C.failure_row("not run: no structure read on this set", project_id="p", company_id=None, now=datetime.now(timezone.utc))])["reason"]
    assert "no structure read on this set" in said


def test_an_opening_is_not_a_opening():
    from pathlib import Path
    src = (Path(C.__file__).parent / "plan_clash_concrete.py").read_text(encoding="utf-8")
    assert "{'a' if len(dh) == 1 else len(dh)} {kind_}" not in src


def test_what_is_the_same_on_several_floors_is_said_once():
    from lib import plan_clash_concrete as X
    base = [{"floor": str(f), "_geo": {"n": n}} for f, n in ((4, 1), (5, 1), (6, 1), (7, 2), (8, 2), (9, 2), (10, 2))]
    words, _more = X._pipe_count_words(base)
    assert words == "2 pipes (1 each on the 4th floor, the 5th floor and the 6th floor)"
    assert X._pipe_count_words(base[2:])[0] == "2 pipes (1 on the 6th floor)"


def test_a_column_beside_a_stair_is_not_called_the_stair_wall():
    from lib import plan_clash_concrete as X
    lift = {"kind": "stair wall", "by": [{"text": "Elevator"}]}
    assert X.side_phrase(lift, "column") == "Column, by the stair and Elevator"
    assert X.side_phrase({"kind": "elevator wall", "by": []}, "column") == "Column, by the elevator"
    assert X.side_phrase({"kind": "elevator wall", "by": []}, "beam") == "Beam, by the elevator"
    # a wall keeps its name, and the name that gave it is not denied
    assert X.side_phrase(lift, "wall") == "Stair wall, by Elevator"
    assert X.side_phrase({"kind": "stair wall", "by": []}, "wall") == "Stair wall; no other room name is printed within 16 ft of it"
    assert X.side_phrase({"kind": None, "by": []}, "column") == "Column; no room name is printed within 16 ft of it"
