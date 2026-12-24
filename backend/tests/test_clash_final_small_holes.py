"""A hole is known by its size in the building, whatever the scale of the paper; a round mark left out is named, and never lets "no hole" be said."""
import itertools

import pytest

from lib import plan_sleeves as SL
from tests.test_plan_sleeves import COL, Page, legend, ring, with_col

PPI = {'1/4"': 1.5, '3/16"': 1.125, '1/8"': 0.75}


def paper(note, holes, more=()):
    """a sleeve drawing with a printed scale (None: none) and holes [(real inches, system, printed?)]"""
    d, w = legend()
    ppi = PPI.get(note, more[0] if more else 1.5)
    for i, (size, system, printed) in enumerate(holes):
        x, y = 60 + 40 * (i % 14), 60 + 40 * (i // 14)
        d.append(with_col(ring(x, y, size * ppi), COL[system]))
        if printed:
            w.append((str(size), x, y))
    pg = Page(d, w)
    if note:
        pg.directed_word_boxes = [(t, 100 + 30 * i, 600, 126 + 30 * i, 610, "ltr") for i, t in enumerate(["SCALE:", note, "=", "1'-0\""])]
    return pg


@pytest.mark.parametrize("note, size, system", itertools.product(PPI, [2, 3, 4, 6, 12], ["vent", "dcw", "gas"]))
def test_a_hole_is_read_at_every_scale(note, size, system):
    got = SL.read_sheet(paper(note, [(size, system, True)]))
    assert [(s["system"], s["printed_size_in"]) for s in got["sleeves"]] == [(system, size)] and not got["left_out"]


@pytest.mark.parametrize("ppi", PPI.values())
def test_the_rings_say_the_scale_when_the_note_is_from_another_print(ppi):
    holes = [(s, "sanitary", True) for s in (4, 6, 8, 4, 6, 8, 4, 6, 8, 4, 6, 8)] + [(2, "dcw", True)] * 3
    d = paper(None, holes, (ppi,))
    d.directed_word_boxes = paper('1/4"', []).directed_word_boxes
    got = SL.read_sheet(d)
    assert len(got["sleeves"]) == 15 and not got["left_out"]


@pytest.mark.parametrize("size, why", [(0.9, "too small"), (40, "too large")])
@pytest.mark.parametrize("note", PPI)
def test_a_mark_of_no_pipes_size_is_left_out_by_name(note, size, why):
    got = SL.read_sheet(paper(note, [(size, "vent", False), (4, "vent", True)]))
    assert len(got["sleeves"]) == 1
    (o,) = got["left_out"]
    assert o["system"] == "vent" and why in o["why"] and (o["x"], o["y"]) == (60, 60)


def test_with_no_scale_a_small_ring_is_left_out_and_the_reason_is_the_scale():
    got = SL.read_sheet(paper(None, [(2, "dcw", True), (4, "dcw", True)], (0.75,)))
    assert len(got["sleeves"]) == 1 and "the scale of the sheet is not known" in got["left_out"][0]["why"]


def test_a_round_mark_not_drawn_as_a_ring_is_left_out_by_name_and_other_colours_are_not():
    pg = paper('1/4"', [(4, "vent", True)])
    eight = ring(300, 300, 6)
    pg.drawings += [dict(eight, items=eight["items"] * 2, colour=COL["gas"]), dict(ring(400, 300, 6), filled=True, colour=COL["dcw"]), dict(ring(500, 300, 2), colour=(120, 120, 120))]
    got = SL.read_sheet(pg)
    assert sorted((o["system"], o["why"]) for o in got["left_out"]) == [("dcw", "not drawn as a plain ring"), ("gas", "not drawn as a plain ring")]


def places(left_at=None, system="sanitary", concrete=False):
    from lib import plan_clash as C
    from tests import test_clash_concrete_rules as R
    pipes = [R.stack(400, 300, systems=("sanitary",)), R.stack(600, 300, systems=("dcw",), tag="CW-1")]
    holes = [R.sleeve(600, 300, 4, system="dcw"), R.sleeve(900, 600, 4, system="sanitary"), R.sleeve(1000, 600, 4)]
    sheet = {"record_type": "sleeve_sheet", "status": "read", "track": "t", "floor": "3", "a_sheet": dict(R.A3), "sheet": {"page_id": "sl3", "sheet_title": "3RD FLOOR SLEEVES"},
             "left_out": [{"system": system, "why": "too small to be a pipe hole", "at_sheet": [500.0, 300.0], "at_arch": list(left_at), "across_in": 1.0}] if left_at else []}
    rows = [R.struct("column", R.box(390, 290, 20, 20) if concrete else R.box(100, 100, 20, 20))]
    return C.check_gated(rows, pipes, R.PAGES, sleeves=holes, scales=R.SCALES, sleeve_sheets=[sheet])


def test_no_hole_is_not_said_of_a_pipe_with_a_mark_left_out_near():
    bare = [r for r in places()["inconsistencies"] if r.get("difference") == "no_sleeve" and r.get("listed")]
    assert [sl["state"] for r in bare for sl in r["slots"]] == ["none"]
    res = places((405, 300))
    got = [r for r in res["inconsistencies"] if r.get("difference") == "no_sleeve" and r.get("listed")]
    assert [sl["state"] for r in got for sl in r["slots"]] == ["left_out"]
    from lib import plan_clash_concrete as X
    (it,) = X.no_hole_places(got, lambda f: "floor 3")
    assert it["status"] != "flag" and "could not be read as a hole" in it["title"] and "no hole" not in " ".join(it["story"]).lower()
    (n,) = [n for n in res["not_checked"] if n.get("what") == "sleeve symbols"]
    from lib import plan_clash_pages as P
    line = P.refusal_line(n)
    assert line.startswith("1 round mark on the sleeve drawing") and "too small to be a pipe hole" in line and "7 in across and 4 in down" in line


@pytest.mark.parametrize("at, system", [((500, 300), "sanitary"), ((405, 300), "gas")])
def test_a_mark_far_away_or_of_another_kind_changes_nothing(at, system):
    got = [r for r in places(at, system)["inconsistencies"] if r.get("difference") == "no_sleeve" and r.get("listed")]
    assert [sl["state"] for r in got for sl in r["slots"]] == ["none"]


def test_a_pipe_in_concrete_with_a_mark_left_out_near_is_not_said_to_have_no_hole():
    assert places(concrete=True)["flags"][0]["evidence"]["none_within_match"] is True
    assert places((405, 300), concrete=True)["flags"][0]["evidence"]["none_within_match"] is False
