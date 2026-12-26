"""A pipe in a stair or an elevator opening: a kind with no place there is for the engineer, one nobody could read is asked about, one that may stand there is no place."""
import json

import pytest

from lib import plan_clash as C
from tests import test_a_missing_hole_is_said_truly as A
from tests import test_pipes_and_holes_are_matched_one_to_one as T


def _list(kinds, tag, name):
    ps, hs = [], []
    for g in range(6):                       # six groups in their holes: the drawings are proven to line up
        for fl in ("3", "4"):
            ps += T.group(200 + 150 * g, 900, tag=f"P-{g + 1}", fl=fl)
            hs += A.own_holes(200 + 150 * g, 900, fl=fl)
    pipe = T.pipe(2500, 300, kinds, tag)
    st = T.FAR + [T.member("slab_opening", 2440, 240, 100, 200)]
    facts = {"labels": {p: [{"text": name, "x": T.pt(2480), "y": T.pt(330)}] for p in ("a3", "a4")}}
    tr, sc = {str(p["page_id"]): "t" for p in T.PAGES}, {"a3": T.PPI, "a4": T.PPI}
    res = C.check_gated(st, ps + [pipe], T.PAGES, sleeves=hs, scales=sc, page_tracks=tr, facts=facts, sleeve_sheets=[])
    res["plan_differences"] = []
    res["more"] = C.more_checks(res, structure=st, plumbing=ps + [pipe], sleeves=hs, pages=T.PAGES, page_tracks=tr, sleeve_sheets=[], scales=sc, facts=facts, open_page=None)
    return [i for i in json.loads(json.dumps(T.payload(res), default=str))["items"] if "opening" in i["title"] and "inside" in i["title"]]


@pytest.mark.parametrize("name, use", [("STAIR B", "a stair"), ("ELEVATOR", "an elevator shaft")])
@pytest.mark.parametrize("kinds, word", [(("storm",), "Storm drain"), (("gas",), "Gas"), (("sanitary",), "Drain")])
def test_a_known_kind_with_no_place_there_is_for_the_engineer(kinds, word, name, use):
    (i,) = _list(kinds, "ST-1", name)
    said = " ".join(i["story"])
    assert i["status"] == "flag" and f"{word} pipes have no place in {use}." in said and "standpipe" not in said and "may stand" not in said


@pytest.mark.parametrize("name", ["STAIR B", "ELEVATOR"])
@pytest.mark.parametrize("tag", ["SP-1", "FSP-1", "STP-2", "XYZ-9", None])
def test_a_kind_nobody_could_read_is_asked_about_on_site(tag, name):
    (i,) = _list((), tag, name)
    said = " ".join(i["story"])
    assert i["status"] == "within_tolerance" and "It could not be read which pipe it is" in said and "Check on site which pipe it is" in said
    assert "engineer" not in said.lower() and "no place" not in said


@pytest.mark.parametrize("kind", ["fire", "fire protection", "fire standpipe", "sprinkler", "standpipe"])
def test_a_pipe_that_serves_the_stair_is_no_place(kind):
    assert _list((kind,), "SP-1", "STAIR B") == []


def test_no_sentence_names_a_kind_that_may_stand_there_and_flags_it():
    for name in ("STAIR B", "ELEVATOR"):
        for kinds in ((), ("storm",), ("sanitary", "vent"), ("standpipe",), ("standpipe", "storm"), ("sprinkler",)):
            for i in _list(kinds, "Q-1", name):
                if i["status"] == "flag":
                    assert not any(w in " ".join(i["story"]).lower() for w in ("standpipe", "sprinkler", "may stand"))
