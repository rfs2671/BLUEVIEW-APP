"""The reasons on the list are sentences a superintendent reads: a capital after a full stop, no word twice, no word of the program."""
import importlib
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def _p():
    try:
        return importlib.import_module("lib.plan_clash_plain")
    except ImportError as e:
        raise AssertionError(f"no such step: {e}")


@pytest.mark.parametrize("was,now", [
    ("it is not confirmed. pipes through beams are not checked", "it is not confirmed. Pipes through beams are not checked"),
    ("a hole 8 in. wide by 3 ft. long", "a hole 8 in. wide by 3 ft. long"),
    ("it goes there. 12 x 14 in opening", "it goes there. 12 x 14 in opening"),
    ("near the store and and 2 more", "near the store and 2 more"), ("floors 2 and and 3", "floors 2 and 3"), ("drawn in in the wall", "drawn in the wall"),
    ("10 ft 4 in x 22 in in the slab of floor 2", "10 ft 4 in x 22 in in the slab of floor 2"), ("7 1/2 in in the wall", "7 1/2 in in the wall"),
    ("P-100.00: title 'SITE PLAN & LEGEND' names no level", 'P-100.00: its title "SITE PLAN & LEGEND" names no floor'),
    ("title \"OWNER'S PLAN\" names no level", 'its title "OWNER\'S PLAN" names no floor'),
    ("Compared as it is drawn.", "Compared as it is drawn."), (None, None), ("", "")])
def test_a_reason_is_a_sentence(was, now):
    assert _p().sentence(was) == now
    assert _p().sentence(now) == now                                     # said twice it stays


def test_a_wall_of_the_frame_is_named_as_on_the_drawing():
    assert _p().what("frame S-200.00 SW 1 (shear wall)") == "Shear wall SW 1 on S-200"
    assert _p().what("Pipes on P-101") == "Pipes on P-101"


def test_the_route_says_it():
    from lib import plan_clash as C
    rows = [{"record_type": "clash_summary", "emit_version": C.EMIT_VERSION, "computed_at": "2026-01-01T00:00:00+00:00", "summary": {}, "limits": []},
            {"record_type": "clash_not_checked", "what": "frame", "label": "S-200 SW 1 (shear wall)", "track": "t", "level": "FLOOR_1", "reason": "it is not placed. no plan of this floor"}]
    n = C.route_payload(rows)["not_checked"][0]
    assert n["what"] == "Shear wall SW 1 on S-200" and "No plan of this floor" in n["why"]


def test_a_room_is_not_named_by_the_first_half_of_a_note():
    from lib.plan_clash_rooms import clean_name
    assert clean_name("ELECTRIC FURNACES AND") == "ELECTRIC FURNACES" and clean_name("MOP & BROOM") == "MOP & BROOM" and clean_name("LAUNDRY") == "LAUNDRY"


def test_a_kind_that_is_not_told_makes_a_whole_sentence():
    from lib import plan_clash_concrete as X
    assert X._kinds_of({"kinds": ["storm", "sanitary"]}) == "another of these pipes"


def test_plans_that_lie_on_the_floor_plan_are_not_said_to_be_missing():
    """Floor 3 has its frame and its plumbing plan on the architect's plan, and only sideways pipes were read on it."""
    from tests import test_clash_steel_buildings as T
    st, pl = T.base()
    for f in "123":
        pl.append(T.line_run(f, ((100, 100), (300, 100))))
    pl = [r for r in pl if not (r["record_type"] == "stack" and r["plumbing_page_id"] == "p3")]
    said = " ".join(str(n.get("line") or n.get("why")) for n in T.payload(st, pl)[0]["not_checked"])
    assert "no pipe that goes up through the floor could be read on the plumbing plan there" in said and "could not be laid on the architect's plan" not in said


def test_a_pipe_whose_tag_was_not_read_is_not_said_to_have_none():
    from tests import test_clash_steel_buildings as T
    st, pl = T.base()
    st += [T.member("beam", f, (100, 100, 300, 108)) for f in "12"]
    pl += [T.pipe(f, 200, 104, tag=None) for f in "12"]
    said = " ".join(" ".join(i["story"]) + str(i.get("place")) for i in T.places(T.payload(st, pl)[0]))
    assert "no tag that could be read" in said and "without a tag" not in said
