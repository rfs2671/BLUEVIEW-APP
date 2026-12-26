"""Words and counts of the clash list that a reviewer found untrue on real sets, each on a generated plan with a known truth: pipes that only go
up, drains compared like with like, a vent drawn in two places, pipes in a shaft the architect names, and the pipes that were not compared."""
import json
import os
import random
import re
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from lib import plan_clash as C  # noqa: E402
from lib import plan_clash_more as M  # noqa: E402
from lib import plan_clash_pages as P  # noqa: E402
from lib import plan_clash_rooms as R  # noqa: E402
from lib.plan_clash_list import every_place  # noqa: E402
from tests import test_a_missing_hole_is_said_truly as A  # noqa: E402
from tests import test_clash_pipes_in_open_floor as O  # noqa: E402
from tests import test_clash_steel_buildings as S  # noqa: E402
from tests import test_pipes_and_holes_are_matched_one_to_one as H  # noqa: E402
from tests import test_vents_and_drains_without_a_tag_are_read as V  # noqa: E402


# ── pipes that go up ───────────────────────────────────────────────────────

def _words(i):
    return " ".join([i["title"], *i["story"], *(f"{d['label']}: {d['value']}" for d in i["detail"])])


@pytest.mark.parametrize("how", ["lettered", "picture"])
def test_a_pipe_that_only_goes_up_is_not_said_to_need_a_hole_or_to_come_up_there(how):
    p = O.plan()
    kw = {"notes": ("CW UP",)} if how == "lettered" else {"notes": (), "note_ocr": {"left": '2" CW UP', "right": "LAV-1"}}
    (i,), _l = O.run(p, O.rows_for(p, [(240, 30)], **kw), [O.CORR(p)])
    said = _words(i)
    assert i["status"] == M.SITE and i["goes_up"]
    assert not re.search(r"come[s]? up (in|through)|not read|no hole for", said), said
    assert "goes up from here" in said and "UP" in said


def test_a_line_that_meets_the_pipe_is_said_as_a_turn_and_a_short_piece_is_not():
    # a long line, a line broken by its letters, a short piece, a short piece and one far beyond it, and a line that only passes by
    for pieces, turned in (([(0, 60)], True), ([(0, 5), (13, 18), (28, 60)], True), ([(0, 3)], False), ([(0, 3), (40, 60)], False), ([(6, 60)], False)):
        p = O.plan()
        rows = O.rows_for(p, [(240, 30)], pipe_layers=["P-COLD"])
        for d in p.drawings[-4:]:
            d["layer"] = "P-COLD"
        for a, b in pieces:
            p.line((241.4 + a, 30), (241.4 + b, 30), colour=O.BLACK)
            p.drawings[-1]["layer"] = "P-COLD"
        (i,), _l = O.run(p, rows, [O.CORR(p)])
        assert ("drawn sideways" in _words(i)) is turned, (pieces, _words(i))


@pytest.mark.parametrize("note,want", [({"left": "CW UP", "right": ""}, "up"), ({"left": "S DN"}, "down"), ({"left": "S UP & DN"}, "down"), ({"left": "UP", "right": "DN"}, "unclear"),
                                       ({"left": "UP FROM CELLAR"}, ""), ({"left": "CW RISER"}, ""), ({"left": '4" V.T.R. UP'}, "up"), ({"left": "BT-1", "right": "V UP"}, "up"),
                                       ({}, ""), (None, ""), ({"left": "CUP"}, ""), ({"left": "UP TO ROOF"}, "")])
def test_what_a_note_read_from_its_picture_shows(note, want):
    assert R.ocr_way({"note_ocr": note}) == want


def test_an_up_read_from_a_picture_is_no_proof_where_the_pipe_stands_on_a_lower_floor_too():
    assert R.ocr_way({"note_ocr": {"left": "S UP"}, "_below": True}) == ""


# ── drains ─────────────────────────────────────────────────────────────────

RD = lambda x, y=800: V._symbol("roof drain", x, y)
WORD = lambda t, x, y=800: V._w(t, x, y)


def test_two_roof_drains_where_the_architect_prints_one_is_a_different_number():
    s = [RD(1000), RD(1012), RD(1600), RD(1612)]
    items, _l = V._run(V._row(s), arch=[WORD("R.D.", 1006), WORD("R.D.", 1606)])
    assert [i["title"] for i in items] == ["The two plans show a different number of roof drains"]
    assert "2 roof drains side by side at each of 2 places" in items[0]["story"][0] and "prints 1" in items[0]["story"][0]
    assert V._run(V._row(s), arch=[WORD("R.D.", x) for x in (996, 1016, 1596, 1616)])[0] == []


def test_a_drain_is_compared_only_with_a_drain_of_its_sort_that_is_not_another_ones():
    """A floor drain in the heater room 14 ft from an area drain: the architect's area drain is the plumber's own area drain's, and says nothing of it."""
    s = [V._symbol("area drain", 1000, 800), V._symbol("drain", 1000 + 168 * V.PPI, 800, "drain", "D")]
    items, lines = V._run(V._row(s), arch=[WORD("A.D.", 1003)])
    assert items == []
    assert any("1 drain" in l["what"] and "another drain" in l["why"] for l in lines if l["state"] == "not_compared"), lines


@pytest.mark.parametrize("word", ("R.D.", "A.D.", "F.D."))
def test_a_drain_whose_sort_is_not_printed_is_not_held_against_a_named_sort_far_away(word):
    """A drain in a machine room under the roof and the architect's roof drains 35 ft off: which sort it is, no drawing says."""
    s = [V._symbol("drain", 1000, 800, "drain", None)]
    items, lines = V._run(V._row(s), arch=[WORD(word, 1000 + 420 * V.PPI)])
    assert items == []
    gap = [l for l in lines if l["state"] == "not_compared" and "1 drain" in l["what"] and "architect's drains" in l["what"]]
    assert len(gap) == 1 and "does not say which sort" in gap[0]["why"] and f'"{word}"' in gap[0]["why"], lines
    # a drain of that very sort, or a word that names no sort, is still held against it
    named = {"R.D.": "roof drain", "A.D.": "area drain", "F.D.": "floor drain"}[word]
    assert len(V._run(V._row([V._symbol(named, 1000, 800)]), arch=[WORD(word, 1000 + 420 * V.PPI)])[0]) == 1
    assert len(V._run(V._row(s), arch=[WORD("DRAIN", 1000 + 420 * V.PPI)])[0]) == 1


@pytest.mark.parametrize("seed", range(25))
def test_the_number_of_drains_is_told_where_it_differs_and_nowhere_else(seed):
    rnd = random.Random(seed)
    s, words, differ = [], [], 0
    for k in range(rnd.randint(1, 5)):
        x, n = 300 + 400 * k, rnd.randint(1, 2)
        m = rnd.randint(1, 2)
        s += [RD(x + 12 * j) for j in range(n)]
        words += [WORD("R.D.", x + 12 * j) for j in range(m)]
        differ += n > m
    items, _l = V._run(V._row(s), arch=words)
    got = [i for i in items if "different number" in i["title"]]
    assert len(items) == len(got) == bool(differ)
    assert not got or (f"at each of {differ} places" if differ > 1 else " here") in got[0]["story"][0]


# ── a vent drawn in two places ─────────────────────────────────────────────

def test_a_pipe_some_floors_draw_elsewhere_is_one_line_that_asks_the_plumber():
    st, pl = S.base("1234")
    st += [S.member("shear_wall", f, (100, 100, 106, 220), "SW 1") for f in "1234"]
    pl += [S.pipe(f, 103, 160 if f != "4" else 184, "V-4", system="vent") for f in "1234"] + [S.pipe(f, 800, y, t) for f in "1234" for y, t in ((300, "V-7"), (500, "V-8"))]
    p, res = S.payload(st, pl, floors="1234")
    line, = [i for i in p["inconsistencies"] if "V-4" in json.dumps(i)]
    assert "ask the plumber" in line["plain"].lower() and "turns there" in line["plain"] and "about 2 ft" in line["plain"]
    assert "P-204" in line["plain"] and not re.search(r"ruling|drafting error", json.dumps(line), re.I)


# ── pipes in a shaft the architect names ───────────────────────────────────

def _open(name, pipes=2):
    ps, hs = [], []
    for g in range(6):
        ps += H.group(200 + 150 * g, 900, tag=f"P-{g + 1}")
        hs += A.own_holes(200 + 150 * g, 900)
    for k in range(pipes):
        ps += H.group(245 + 30 * k, 250, tag=f"P-{7 + k}")
    labels = {"labels": {p: [{"text": name, "x": H.pt(270), "y": H.pt(240)}] if name else [] for p in ("a3", "a4")}}
    pages = H.PAGES
    res = C.check_gated(H.FAR, ps, pages, sleeves=hs + [H.opening(235, 235, 72, 40)], scales={"a3": H.PPI, "a4": H.PPI}, facts=labels,
                        page_tracks={p["page_id"]: "t" for p in pages})
    res["plan_differences"] = []
    res["more"] = C.more_checks(res, structure=H.FAR, plumbing=ps, sleeves=hs, pages=pages, page_tracks={p["page_id"]: "t" for p in pages}, scales={"a3": H.PPI, "a4": H.PPI}, facts=labels)
    return every_place(json.loads(json.dumps(H.payload(res), default=str))["items"])


@pytest.mark.parametrize("name", ["PLUMBING SHAFT", "MECH SHAFT", "CHASE", "PIPE SHAFT"])
def test_pipes_in_an_opening_the_architect_names_a_shaft_are_one_place_to_check_on_site(name):
    got = _open(name)
    assert [i["status"] for i in got] == ["within_tolerance"], [(i["title"], i["status"]) for i in got]
    assert "no place" not in json.dumps(got) and name.lower() in json.dumps(got).lower()


# ── what was not compared ──────────────────────────────────────────────────

@pytest.mark.parametrize("seed", range(20))
def test_pipes_not_compared_are_one_line_a_sheet_and_reason_and_none_is_lost(seed):
    rnd = random.Random(seed)
    why = ["no architect plan is titled FLOOR_9", "the arrow of its tag does not end at a pipe", "registration not usable"]
    rows = [{"what": "stack", "plumbing_sheet": f"P-20{rnd.randint(1, 3)}.00", "label": f"P-201.00 S-{k}", "reason": rnd.choice(why), "track": rnd.choice(["filed", "post_co"])}
            for k in range(rnd.randint(1, 90))] + [{"what": "structure pair", "reason": "x", "label": "S-101 on A-101"}]
    lines, rest = P.pipe_lines(rows)
    assert [r["what"] for r in rest] == ["structure pair"]
    assert sum(l["count"] for l in lines) == len(rows) - 1 and len(lines) <= 3 * 3 * 2
    assert len({(l["track"], l["line"]) for l in lines}) == len(lines)
    for l in lines:
        assert "not compared with the structural plans and the sleeve drawings" in l["line"] and l["line"].startswith(f"{l['count']} pipe")


def test_the_lists_not_checked_lines_do_not_grow_with_the_pipes():
    def lines(n):
        st, pl = S.base()
        pl += [dict(S.pipe("1", 0, 0, f"V-{k}"), status="refused", footprint_arch=None, placement_refused="the arrow of its tag does not end at a pipe") for k in range(n)]
        return [str(x.get("line")) for x in S.payload(st, pl)[0]["not_checked"]]
    few, many = lines(3), lines(60)
    assert len(few) == len(many)
    assert any("60 pipes with a round tag" in s for s in many), many


def test_pits_against_meters_and_boilers_is_named_as_not_made():
    st, pl = S.base()
    p, _ = S.payload(st, pl)
    assert any("pits" in str(n.get("line") or n.get("what")).lower() for n in p["not_checked"])


def test_a_sheet_refused_whole_takes_its_pipes_of_the_same_reason_into_its_line():
    why = "0 architectural plans titled FLOOR_4"
    rows = [{"what": "pipes", "plumbing_sheet": "P-104.00", "label": "P-104.00 pipes", "reason": f"the plumbing sheet's pipes are not placed on an architectural plan: {why}", "track": "filed"}]
    rows += [{"what": "stack", "plumbing_sheet": "P-104.00", "label": f"P-104.00 {t}", "reason": f"the stack has no footprint on an architectural plan: {why}", "track": "filed"} for t in ("S-1", "S-2", "tag unread")]
    rows += [{"what": "stack", "plumbing_sheet": "P-104.00", "label": "P-104.00 V-9", "reason": "the tag has no leader leaving its rim", "track": "filed"}]
    lines, rest = P.pipe_lines(rows)
    said = [P.refusal_line(r) for r in rest]
    assert len(said) == 1 and "The pipes of plumbing plan P-104 (3 of them with a round tag) were not compared" in said[0] and "floor 4" in said[0]
    assert [l["line"] for l in lines] == ["1 pipe with a round tag on plumbing plan P-104 (V-9) was not compared with the structural plans and the sleeve drawings: "
                                         "the line from the tag could not be followed to a pipe."]


def test_one_pipe_is_not_called_a_group():
    from lib.plan_clash_rooms import _way_words
    one, two = _way_words("some", 1, [], ["UP and DN"]), _way_words("some", 2, [], ["UP and DN"])
    assert "group" not in one and "may be the one that goes down" in one and "at least one pipe of this group" in two
