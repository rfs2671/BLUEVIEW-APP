"""Floor openings that must not vanish without a word, and floors whose order nothing shows.

Every building here is made by the test. An opening is explained away only by lines that really make a shaft: a cross that runs along its
diagonals, or faces that join into one closed space with nothing drawn through the opening."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from lib import plan_clash_holes as H  # noqa: E402
from lib import plan_clash_more as M  # noqa: E402
from tests.test_clash_floor_holes import Building, house, kind, run  # noqa: E402

AT = (660, 430)


def pieces(x0, x1, y, s, across=False):
    out = [((x, y), (min(x + s, x1), y)) for x in range(x0, x1, s)]
    return [((b, a), (d, c)) for (a, b), (c, d) in out] if across else out


def with_lines(size, lines, boxes=(), crosses=(), limit=16.0):
    b = house(limit=limit)
    b.openings["3"].append((*AT, *size))
    for f in ("2", "3"):
        b.floor_lines[f] += lines
        b.boxes[f] += list(boxes)
        b.drawn[f] += [("X", x, y, w, h) for x, y, w, h in crosses]
    return kind(run(b)[0], "openings_without_shaft")


BLOCKS = {
    "one wall line in 16 in pieces": lambda s: pieces(590, 730, 430, s),
    "a block wall in pieces": lambda s: pieces(590, 730, 427, s) + pieces(590, 730, 433, s),
}


@pytest.mark.parametrize("piece", [4, 8, 16, 30])
@pytest.mark.parametrize("name", BLOCKS)
@pytest.mark.parametrize("size", [(124, 22), (90, 24), (60, 18)])
@pytest.mark.parametrize("turned", [False, True])
def test_short_pieces_of_line_near_the_diagonals_are_no_cross(name, piece, size, turned):
    ink = BLOCKS[name](piece)
    if turned:                                                      # the same drawing on its side, round the opening's middle
        ink = [tuple((AT[0] + y - AT[1], AT[1] + x - AT[0]) for x, y in ln) for ln in ink]
        size = size[::-1]
    it, = with_lines(size, ink)
    assert it["status"] == M.FLAG


@pytest.mark.parametrize("pitch", [2, 3, 4, 6, 12])
@pytest.mark.parametrize("size", [(36, 36), (48, 30), (24, 60)])
def test_small_tile_drawn_in_pieces_explains_nothing(pitch, size):
    ink = [((x, y), (x + pitch, y)) for x in range(600, 720, pitch) for y in range(370, 490, pitch)]
    ink += [((x, y), (x, y + pitch)) for x in range(600, 720, pitch) for y in range(370, 490, pitch)]
    assert len(with_lines(size, ink)) == 1


@pytest.mark.parametrize("size", [(124, 22), (22, 124), (60, 60), (30, 48), (160, 15)])
@pytest.mark.parametrize("grow", [0, 4, -3])
def test_a_real_cross_still_explains_the_opening(size, grow):
    assert with_lines(size, [], crosses=[(*AT, size[0] + grow, size[1] + grow)]) == []


ROUND = lambda w, h, g=3: (AT[0], AT[1], w + 2 * g, h + 2 * g)


@pytest.mark.parametrize("size", [(60, 48), (36, 36), (100, 40)])
def test_walls_that_join_round_the_opening_are_a_shaft(size):
    assert with_lines(size, [], boxes=[ROUND(*size)]) == []


@pytest.mark.parametrize("size", [(60, 48), (36, 36), (100, 40)])
@pytest.mark.parametrize("what", ["wall through it", "counter front", "tub side", "open corner"])
def test_lines_on_four_sides_that_are_no_shaft_are_listed_to_check(size, what):
    (x, y), (w, h) = AT, size
    ink, boxes = [], [ROUND(w, h)]
    if what == "wall through it":
        ink = [((x - 200, y - 3), (x + 200, y - 3)), ((x - 200, y + 3), (x + 200, y + 3))]
    elif what == "counter front":
        ink = [((x - w / 2 - 3, y + 2), (x + w / 2 + 3, y + 2))]
    elif what == "tub side":
        ink = [((x + 2, y - h / 2 - 3), (x + 2, y + h / 2 + 3))]
    else:                                                           # four lines along the sides, and at one corner nothing joins them
        boxes, a, b = [], w / 2 + 5, h / 2 + 5
        ink = [((x - a, y - b), (x + a - 0.28 * w, y - b)), ((x + a, y - b + 0.28 * h), (x + a, y + b)), ((x + a, y + b), (x - a, y + b)), ((x - a, y + b), (x - a, y - b))]
        if 0.28 * min(w, h) < 10:
            return
    it, = with_lines(size, ink, boxes)
    assert it["status"] == M.SITE and "all its sides" in it["story"][0] and "could not tell" in it["story"][1]


@pytest.mark.parametrize("gap", [3, 6, 10])
def test_an_elevator_car_or_a_measure_drawn_in_a_shaft_leaves_it_a_shaft(gap):
    size = (108, 80)
    car = (AT[0], AT[1], size[0] - 2 * gap, size[1] - 2 * gap)
    measure = [((AT[0] - 200, AT[1] + 4), (AT[0] + 200, AT[1] + 4)), ((AT[0] + 9, AT[1] - 200), (AT[0] + 9, AT[1] + 200))]
    assert with_lines(size, measure, boxes=[ROUND(*size), car]) == []


# ── the size limit of the structural notes ─────────────────────────────────

@pytest.mark.parametrize("limit, size, status", [(12, (8, 8), None), (12, (12, 12), None), (12, (12, 6), None), (12, (13, 13), M.SITE), (12, (16, 16), M.FLAG),
                                                 (12, (8, 30), M.FLAG), (24, (24, 24), None), (24, (30, 24), M.FLAG), (None, (18, 18), None), (None, (30, 18), M.FLAG)])
def test_the_limit_of_the_notes_holds_for_structural_openings_too(limit, size, status):
    b = house(limit=limit)
    b.openings["3"].append((*AT, *size))
    items, said = run(b)
    got = kind(items, "openings_without_shaft")
    assert [i["status"] for i in got] == ([status] if status else [])
    text = " ".join(str(r.get("text") or r.get("what")) + str(r.get("why") or "") for r in said if r["kind"] == "openings_without_shaft")
    if status is None:
        assert "1 opening with no shaft drawn at it" in text and "not listed" in text
        assert ("note 5 leaves off" if limit else "no printed size limit") in text
    else:
        assert "not listed" not in text


def test_both_opening_checks_use_one_size():
    b = house(limit=None)
    b.holes["3"].append(("duct openings", 660, 430, (30, 18)))
    b.holes["3"].append(("duct openings", 500, 430, (18, 18)))
    for f in ("2", "3"):
        b.drawn[f] += [("SHAFT", 660, 430), ("SHAFT", 500, 430)]
    got = kind(run(b)[0], "big_openings")
    assert len(got) == 1 and got[0]["status"] == M.SITE              # a side of 18 in with no printed limit is never for certain
    assert "30" in str(got[0]["detail"]) + got[0]["title"]


# ── the order of the floors ────────────────────────────────────────────────

def loft(order):
    b = Building(["1", "2", "3", "4", "mezzanine", "roof"])
    for f in b.floors:
        b.drawn[f] += [("STAIR", 400, 180), ("ELEV", 620, 180)]
        b.openings[f] += [(620, 180, 100, 80)]
        far = 60 if f in ("mezzanine", "roof") else 0
        b.holes[f] += [("dcw", 200, 420, 4), ("vent", 212, 420, 6), ("dcw", 300 + far, 480, 4), ("sanitary", 314 + far, 480, 6)]
    b.runs["mezzanine"] += [(300, 480, 360, 480, "cold water"), (314, 481, 374, 481, "sanitary")]
    ctx = b.ctx()
    at = lambda p: next((order.index(f) for f in order if {"roof": "ROOF", "mezzanine": "MEZZ"}.get(f, f"{f}TH") in p["sheet_title"]), 99)
    ctx.pages = sorted(ctx.pages, key=lambda p: (p["discipline"], at(p)))
    return ctx


def test_a_mezzanine_under_the_roof_is_placed_by_the_order_of_the_sheets():
    ctx = loft(["1", "2", "3", "4", "mezzanine", "roof"])
    assert H.Building(ctx, "t").order == ["1", "2", "3", "4", "mezzanine", "roof"]
    rows = M.gather(ctx, modules=[H])
    assert not [r for r in rows if r["record_type"] == "clash_more_item"]    # the sideways pipe on the mezzanine's own plan explains the move
    assert any("mezzanine to 4, roof to mezzanine" in str(r.get("text")) for r in rows)


@pytest.mark.parametrize("order", [["1", "2", "3", "4", "roof", "mezzanine"], ["mezzanine", "1", "2", "3", "4", "roof"]])
def test_a_mezzanine_nobody_can_place_leaves_no_two_floors_neighbours(order):
    ctx = loft(order)
    b = H.Building(ctx, "t")
    assert all(b.adjacent(f, s) is None for f in b.order for s in (1, -1))
    rows = M.gather(ctx, modules=[H])
    assert not [r for r in rows if r["record_type"] == "clash_more_item" and r["kind"] == "holes_floor_to_floor"]
    why = [r for r in rows if r.get("state") == "not_compared" and "between which two floors" in r["why"]]
    assert any("roof" in r["what"] and "4th" in r["what"] or "mezzanine" in r["what"] for r in why) and len(why) == 5


def test_two_trades_that_put_the_mezzanine_in_different_places_show_nothing():
    ctx = loft(["1", "2", "3", "4", "mezzanine", "roof"])
    s = [p for p in ctx.pages if p["discipline"] == "S"]
    m = next(p for p in s if "MEZZ" in p["sheet_title"])
    s.remove(m)
    s.insert(1, m)
    ctx.pages = [p for p in ctx.pages if p["discipline"] != "S"] + s
    assert H.Building(ctx, "t").mezz is None


# ── rain water that starts on a floor ──────────────────────────────────────

@pytest.mark.parametrize("word", ["TERRACE", "BALCONY", "ROOF DECK", "SETBACK ROOF", "EXTERIOR", None])
@pytest.mark.parametrize("above", [False, True])
def test_a_storm_hole_with_none_under_it_is_a_start_to_check_on_site(word, above):
    b = house()
    for f in ("3", "4", "roof") if above else ("3",):
        b.holes[f].append(("storm", 60, 430, 8))
    if word:
        b.drawn["3"].append((word, 60, 410))
    it, = kind(run(b)[0], "holes_floor_to_floor")
    assert it["status"] == M.SITE and "starts on floor 3" in it["title"] and "terrace" in it["story"][1] and "under this slab" in it["story"][1]
    assert ("no hole of the kind on the sleeve plan of floor 4" in str(it["detail"])) is not above


def test_a_storm_hole_that_moved_is_still_for_the_engineer():
    b = house()
    for i, f in enumerate(b.floors):
        b.holes[f].append(("storm", 620 + (30 if i >= 2 else 0), 430, 8))
    it, = kind(run(b)[0], "holes_floor_to_floor")
    assert it["status"] == M.FLAG and "does not line up" in it["title"]
