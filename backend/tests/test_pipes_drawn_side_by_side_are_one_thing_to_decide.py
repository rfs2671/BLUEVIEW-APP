"""The pipes of a riser are drawn as symbols in a row: at several risers it is one line of the engineer's list, every riser and sleeve named, and nothing else
gives way to it (lib.plan_sleeve_engineer). Made-up holes."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from lib import plan_sleeve_engineer as E  # noqa: E402
from lib import plan_sleeve_sheet as H  # noqa: E402


def pipe(no, tag, x, y=0.0, d=6.0):
    return {"no": no, "tag": tag, "service": "sanitary", "at_pt": [x, y], "tolerance_in": 0.5, "pipe_size": {"inches": 4.0}, "hole": {"d_in": d, "status": "user_rule"}, "shape": "round"}


def doc(*sleeves, members=()):
    return {"sleeves": list(sleeves), "frame": {"ppi": 1.0}, "frame_members": list(members)}


def riser(tag, at, first, d=6.0):
    return [pipe(first + k, tag, at + 3.0 * k, d=d) for k in range(3)]


def test_two_risers_with_their_pipes_too_close_are_one_line_that_names_them_all():
    got = E.decided(doc(*riser("P-1", 0, 1), *riser("P-2", 500, 4)))
    t, = got["trouble"]
    assert "At 2 risers" in t["text"] and "P-1: 1 to 3" in t["text"] and "P-2: 4 to 6" in t["text"] and t["of"] == [1, 2, 3, 4, 5, 6]
    assert all(s["trouble"] == [1] and not H.is_red(s) for s in got["sleeves"])


def test_one_riser_keeps_the_line_it_had():
    got = E.decided(doc(*riser("P-1", 0, 1), pipe(4, "P-2", 900)))
    assert [t["text"] for t in got["trouble"]] == ["Sleeves 1 to 3 overlap: one opening for all of them, or pipes moved apart."] and H.is_red(got["sleeves"][0])


def test_pipes_of_two_risers_in_one_another_are_not_put_in_that_line():
    got = E.decided(doc(*riser("P-1", 0, 1), *riser("P-2", 500, 4), pipe(7, "P-3", 900), pipe(8, "P-4", 902)))
    assert len(got["trouble"]) == 2 and any(t["of"] == [7, 8] and "overlap" in t["text"] for t in got["trouble"])
    assert H.is_red(got["sleeves"][6]) and not H.is_red(got["sleeves"][0])


def test_a_pipe_in_a_column_stays_red_and_keeps_both_numbers():
    col = {"id": "c1", "kind": "column", "tag": "C1", "material": "steel", "sheet": "S-101", "polygon_pt": [[-4, -4], [2, -4], [2, 4], [-4, 4]], "tolerance_in": 0.5}
    got = E.decided(doc(*riser("P-1", 0, 1), *riser("P-2", 500, 4), members=[col]))
    s = got["sleeves"][0]
    assert len(s["trouble"]) == 2 and H.is_red(s) and not H.is_red(got["sleeves"][5])


def test_a_size_nobody_knows_is_said_in_the_line():
    rows = riser("P-1", 0, 1) + riser("P-2", 500, 4)
    rows[1]["hole"] = {"d_in": None, "status": "to_confirm"}
    rows[1]["pipe_size"] = {"inches": None}
    t, = E.decided(doc(*rows))["trouble"]
    assert "The size of 2 is not known" in t["text"]


def test_deciding_twice_gives_the_same():
    once = E.decided(doc(*riser("P-1", 0, 1), *riser("P-2", 500, 4)))
    assert E.decided(once)["trouble"] == once["trouble"]


def test_a_riser_whose_pipes_stand_in_two_bunches_is_named_once():
    t, = E.decided(doc(*riser("P-1", 0, 1), *[dict(s, no=s["no"] + 6) for s in riser("P-1", 40, 1)], *riser("P-2", 500, 4)))["trouble"]
    assert "At 2 risers" in t["text"] and t["text"].count("P-1") == 1 and "P-1: 1 to 3 and 7 to 9" in t["text"]


def test_every_rule_says_that_insulation_is_not_counted():
    own = {"source": "project_note", "text": "hole = pipe + 1/2 in", "sheet": "P-1", "quote": "1/2 INCH GREATER THAN THE PIPE", "over": "outside"}
    assert H.rule_words(own).endswith('PIPE". ' + H.INSULATION)
    assert H.rule_words({"source": "user_choice", "text": "hole = pipe size + 2 in", "over": "nominal"}).endswith(H.INSULATION)
    other = {"source": "user_choice", "text": "hole = pipe size + 2 in", "over": "nominal", "project_note": {"sheet": "P-1", "quote": "1/2 INCH"}}
    assert H.rule_words(other).endswith('1/2 INCH". ' + H.INSULATION)
    assert H.INSULATION not in H.rule_words(dict(own, over="insulation"))
