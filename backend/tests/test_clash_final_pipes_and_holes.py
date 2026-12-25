"""Every pipe ends in a line: a drain in its own wide hole, a pipe in an opening nobody could read or in a narrow stair, a pipe whose kind has no hole name."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from lib import plan_clash as C  # noqa: E402
from lib import plan_clash_boxes as B  # noqa: E402
from lib import plan_clash_more as M  # noqa: E402
from tests import test_a_missing_hole_is_said_truly as A  # noqa: E402
from tests import test_pipes_and_holes_are_matched_one_to_one as T  # noqa: E402
from tests.test_vents_and_drains_without_a_tag_are_read import FAR, PPI, _hole, _row, _run, _symbol  # noqa: E402

BARE = {"labels": {p: [] for p in ("a3", "a4")}}


def words(*t):
    return {"labels": {p: [{"text": a, "x": T.pt(x), "y": T.pt(y)} for a, x, y in t] for p in ("a3", "a4")}}


class Paper:
    def __init__(self, lines):
        self.drawings = [{"items": [("l", (T.pt(a), T.pt(b)), (T.pt(c), T.pt(d)))], "colour": (0, 0, 0)} for a, b, c, d in lines]
        self.words, self.directed_words = [], []

    def close(self):
        pass


def look(extra_pipes=(), holes=(), structure=(), labels=BARE, paper=None):
    """A floor with six pipe groups that all have their holes, and what the case adds."""
    ps, hs = [], []
    for g in range(6):
        ps += T.group(200 + 150 * g, 900, tag=f"P-{g + 1}")
        hs += A.own_holes(200 + 150 * g, 900)
    plumbing, sleeves, st = ps + list(extra_pipes), hs + list(holes), T.FAR + list(structure)
    tracks, scales = {str(p["page_id"]): "t" for p in T.PAGES}, {"a3": T.PPI, "a4": T.PPI}
    res = C.check_gated(st, plumbing, T.PAGES, sleeves=sleeves, scales=scales, page_tracks=tracks, facts=labels)
    res["plan_differences"] = []
    res["more"] = C.more_checks(res, structure=st, plumbing=plumbing, sleeves=sleeves, pages=T.PAGES, page_tracks=tracks, scales=scales, facts=labels,
                                open_page=(lambda p: Paper(paper) if str(p["page_id"]) == "a3" else None) if paper else None)
    pay = T.payload(res)
    return pay, [r for r in res["more"] if r.get("kind") == B.KIND]


def plain(pay):
    return " ".join(str(q.get("plain") or "") for q in pay["inconsistencies"])


# ── a drain in its own hole, whatever its size ─────────────────────────────

@pytest.mark.parametrize("kind, label", [("floor drain", "FD"), ("area drain", "AD")])
@pytest.mark.parametrize("size", [4, 6, 8, 10, 12])
@pytest.mark.parametrize("off", [0.0, 0.3, 0.8])
def test_a_drain_standing_in_a_hole_has_that_hole(kind, label, size, off):
    hole = dict(_hole("sanitary", 1000 + off * size / 2 * PPI, 800), printed_size_in=size)
    items, _ = _run(_row([_symbol(kind, 1000, 800, "sanitary", label)]), [hole])
    assert items == []


def test_a_wide_hole_beside_a_drain_is_named_with_its_size_and_distance():
    hole = dict(_hole("sanitary", 1000 + 9 * PPI, 800), printed_size_in=10)
    items, _ = _run(_row([_symbol("floor drain", 1000, 800, "drain", "FD")]), [hole, _hole("sanitary", 1000 + FAR, 800)])
    it, = items
    said = it["title"] + " ".join(it["story"])
    assert it["status"] == M.SITE and "10 in wide" in said and "about 9 in away" in said and "no sleeve" not in said


# ── openings nobody could read ─────────────────────────────────────────────

@pytest.mark.parametrize("w, h", [(12, 14), (24, 24), (48, 30)])
@pytest.mark.parametrize("own", [True, False])
def test_a_pipe_in_an_opening_of_an_unread_kind_is_a_place(w, h, own):
    hole = dict(T.opening(302 - w / 4, 298 - h / 2, w, h), system=None)
    pay, rows = look(T.group(300, 300, tag="P-9"), [hole] + (A.own_holes(300, 300) if own else []))
    it, = [r for r in rows if r["record_type"] == "clash_more_item"]
    assert it["status"] == M.SITE and "purpose could not be read" in it["title"] and "P-9" in it["place"] and "Check on site" in it["story"][1]
    if not own:
        assert "every" not in plain(pay) and "could not be read" in plain(pay)


def test_an_unread_opening_the_architect_calls_a_shaft_is_where_pipes_belong():
    hole = dict(T.opening(290, 285, 48, 30), system=None)
    _pay, rows = look(T.group(300, 300, tag="P-9"), [hole] + A.own_holes(300, 300), labels=words(("SHAFT", 305, 300)))
    assert not [r for r in rows if r["record_type"] == "clash_more_item"]


# ── a stair too narrow for a stair's size ──────────────────────────────────

def stair_case(label=None, paper=None, w=42, h=180):
    return look(T.group(2500, 300, tag="P-9"), structure=[T.member("slab_opening", 2480, 240, w, h)], labels=words(label) if label else BARE, paper=paper)[1]


@pytest.mark.parametrize("w, h", [(42, 180), (36, 120), (48, 200)])
def test_pipes_in_a_narrow_opening_with_no_name_are_named_as_not_decided(w, h):
    rows = stair_case(w=w, h=h)
    assert any(r.get("state") == "not_compared" and "P-9" in r["what"] and f"{w} x {h} in" in r["what"] for r in rows)
    assert not any(r.get("state") == "compared" and "structural" in r["text"] for r in rows)


@pytest.mark.parametrize("at", [(2500, 430), (2470, 330), (2500, 230)])
def test_a_stair_name_right_beside_the_opening_names_it(at):
    it, = [r for r in stair_case(("STAIR B", *at)) if r["record_type"] == "clash_more_item"]
    assert it["title"] == "Pipes drawn inside a stair opening" and it["rank"] == M.EXIT
    assert "have no place in a stair" in it["note"] and "standpipe" not in it["note"]


def test_treads_drawn_in_the_opening_make_it_a_stair():
    treads = [(2480, 240 + 11 * k, 2522, 240 + 11 * k) for k in range(17)]
    it, = [r for r in stair_case(paper=treads) if r["record_type"] == "clash_more_item"]
    assert it["title"] == "Pipes drawn inside a stair opening"


def test_a_shaft_the_architect_draws_is_no_place_and_no_gap():
    box = lambda x0, y0, x1, y1: [(x0, y0, x1, y0), (x1, y0, x1, y1), (x1, y1, x0, y1), (x0, y1, x0, y0)]
    rows = look(T.group(2500, 300, tag="P-9"), structure=[T.member("slab_opening", 2490, 285, 36, 36)], paper=box(2488, 283, 2528, 323) + box(2483, 278, 2533, 328))[1]
    assert not [r for r in rows if r["record_type"] == "clash_more_item" or r.get("state") == "not_compared"]


# ── a kind of pipe with no hole name ───────────────────────────────────────

@pytest.mark.parametrize("kind", ["grease waste", "fire standpipe", "condensate", "fuel oil", "acid waste", "refrigerant", "medical air"])
def test_a_pipe_whose_hole_nobody_can_name_is_not_said_to_be_compared(kind):
    pay, _ = look([T.pipe(300, 300, (kind,), "GW-1")])
    said = plain(pay)
    assert "The 25 pipe circles" not in said and "24 of the 25" in said and "1 more could not be judged" in said and "GW-1" in said and "P-103" in said


def test_a_floor_where_every_pipe_was_judged_says_so():
    pay, _ = look()
    assert "The 24 pipe circles" in plain(pay) and "could not be judged" not in plain(pay)
