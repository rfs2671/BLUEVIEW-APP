"""Holes in the floor slabs: big openings the structural plan does not draw, structural openings with nothing at them, and holes that do
not go on from floor to floor.

Every building here is made by the test: columns, slab openings, sleeves and the ink of each sheet at known places. Nothing reads a
drawing. The last test makes random buildings and asks for BOTH directions: every planted fault is listed, and nothing else is."""
import math
import os
import random
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from lib import plan_clash_holes as H  # noqa: E402
from lib import plan_clash_more as M  # noqa: E402

PPI, S_OFF, SL_ERR = 1.125, (-379.0, 147.0), 1.0
COLS = [(60, 60), (290, 52), (505, 66), (742, 58), (66, 300), (281, 318), (515, 296), (735, 307), (58, 545), (300, 560), (498, 533), (744, 551)]


def box(x, y, w, h):
    return [[x - w / 2, y - h / 2], [x + w / 2, y - h / 2], [x + w / 2, y + h / 2], [x - w / 2, y + h / 2]]


def pts(poly, d=(0.0, 0.0)):
    return [[px * PPI + d[0], py * PPI + d[1]] for px, py in poly]


def lines(poly, colour=(0, 0, 0), width=0.72, closed=True):
    n = len(poly)
    it = [("l", tuple(poly[i]), tuple(poly[(i + 1) % n])) for i in range(n if closed else n - 1)]
    xs, ys = [p[0] for p in poly], [p[1] for p in poly]
    return {"items": it, "rect": (min(xs), min(ys), max(xs), max(ys)), "layer": "", "filled": False, "colour": colour, "width": width}


def cloud(x0, y0, x1, y1, n=6):
    """A change cloud round a box: arcs end to end that bulge outward."""
    ring = [(x0 + (x1 - x0) * i / n, y0) for i in range(n)] + [(x1, y0 + (y1 - y0) * i / n) for i in range(n)] \
        + [(x1 - (x1 - x0) * i / n, y1) for i in range(n)] + [(x0, y1 - (y1 - y0) * i / n) for i in range(n)]
    cx, cy, items = (x0 + x1) / 2, (y0 + y1) / 2, []
    for a, b in zip(ring, ring[1:] + ring[:1]):
        out = lambda p: (p[0] + 0.12 * (p[0] - cx), p[1] + 0.12 * (p[1] - cy))
        items.append(("c", a, out(a), out(b), b))
    return {"items": items, "rect": (x0 - 9, y0 - 9, x1 + 9, y1 + 9), "layer": "", "filled": False, "colour": (0, 0, 0), "width": 0.3}


class Page:
    def __init__(self, drawings, words):
        self.drawings, self.directed_word_boxes = drawings, words
        self.words = [(w[1], w[2], w[3], w[4], w[0]) for w in words]
        self.closed = False

    def close(self):
        self.closed = True


class Building:
    """Floors with their own frame on the architect's sheets (each plan is shifted a little, as real sets are)."""

    def __init__(self, floors, limit=16.0):
        self.floors, self.limit = list(floors), limit
        self.shift = {f: (7.0 * i, -4.0 * i) for i, f in enumerate(self.floors)}
        self.holes = {f: [] for f in self.floors}       # (system, x, y, size or (w, h))
        self.openings = {f: [] for f in self.floors}    # (x, y, w, h)
        self.drawn = {f: [] for f in self.floors}       # what the architect draws: (word, x, y) or ("X", x, y, w, h)
        self.struct_ink = {f: [] for f in self.floors}  # ink of an opening the reader missed: (x, y, w, h)
        self.clouds = {f: [] for f in self.floors}
        self.runs = {f: [] for f in self.floors}
        self.sleeve_floors, self.struct_floors = list(floors), list(floors)
        self.redraw = True
        self.opens = []

    def at(self, f, x, y):
        return x + self.shift[f][0], y + self.shift[f][1]

    def ctx(self, pages=True):
        st, sl, red, pl, idx, sheets, scales = [], [], [], [], [], {}, {}
        for i, f in enumerate(self.floors):
            nm = {"roof": "ROOF PLAN", "cellar": "CELLAR FLOOR PLAN"}.get(f, f"{f}TH FLOOR PLAN")
            lv = f"FLOOR_{f}" if f.isdigit() else f.upper()
            a = {"page_id": f"a{f}", "sheet_number": f"A-10{i}.00", "sheet_title": nm}
            s, k = {"page_id": f"s{f}", "sheet_number": f"S-20{i}.00", "sheet_title": nm}, {"page_id": f"k{f}", "sheet_number": None, "sheet_title": f"{nm} SLEEVES"}
            idx += [dict(a, discipline="A"), dict(s, discipline="S"), dict(k, discipline="P")]
            scales[a["page_id"]] = PPI
            reg = {"max_in": SL_ERR * PPI / 1.5, "usable": True}
            row = lambda el, poly: {"track": "t", "element": el, "level": lv, "polygon_a": pts(poly), "polygon_s": pts(poly, S_OFF), "placement": "placed",
                                    "a_sheet": a, "s_sheet": s, "registration": reg, "attrs": {"material": "concrete", "drawn_as": "at_level"}}
            ink, words = [], []
            for x, y in COLS:
                p = box(*self.at(f, x, y), 12, 24)
                if f in self.struct_floors:
                    st.append(row("column", p))
                if self.redraw:
                    red.append({"track": "t", "element": "column", "level": lv, "polygon_a": pts(p), "a_sheet": a})
            for x, y, w, h in self.openings[f]:
                p = box(*self.at(f, x, y), w, h)
                st.append(row("slab_opening", p))
                q = pts(p, S_OFF)
                ink += [lines(q), lines([q[0], q[2]], closed=False), lines([q[1], q[3]], closed=False)]
            for x, y, w, h in self.struct_ink[f]:
                q = pts(box(*self.at(f, x, y), w, h), S_OFF)
                ink += [lines([q[0], q[1]], closed=False), lines([q[1], q[2]], closed=False), lines([q[2], q[3]], closed=False)]
            for x, y, w, h in self.clouds[f]:
                q = pts(box(*self.at(f, x, y), w, h), S_OFF)
                ink.append(cloud(*q[0], *q[2]))
            sheets[s["page_id"]] = lambda ink=ink: Page(ink, [])
            arch = []
            for d in self.drawn[f]:
                x, y = self.at(f, d[1], d[2])
                if d[0] == "X":
                    q = pts(box(x, y, d[3], d[4]))
                    arch += [lines([q[0], q[2]], closed=False), lines([q[1], q[3]], closed=False)]
                else:
                    words.append((d[0], x * PPI - 14, y * PPI - 4, x * PPI + 14, y * PPI + 4, "ltr"))
            sheets[a["page_id"]] = lambda arch=arch, words=words: Page(arch, words)
            if f in self.sleeve_floors:
                for system, x, y, size in self.holes[f]:
                    X, Y = self.at(f, x, y)
                    fp = {"type": "rect", "polygon": pts(box(X, Y, *size))} if isinstance(size, tuple) else {"type": "circle", "x": X * PPI, "y": Y * PPI, "r": size * PPI / 2}
                    sl.append({"track": "t", "record_type": "sleeve", "floor": f, "system": system, "printed_size_in": list(size) if isinstance(size, tuple) else size,
                               "footprint_arch": fp, "registration": reg, "sheet": k, "a_sheet": a})
            seg = [[*(v for p in ((x0, y0), (x1, y1)) for v in (self.at(f, *p)[0] * PPI, self.at(f, *p)[1] * PPI)), None] for x0, y0, x1, y1 in self.runs[f]]
            pl.append({"track": "t", "record_type": "pipe_segments", "level": None, "plumbing_sheet": f"P-30{i}.00", "a_sheet": a, "segments": seg, "curves": []})

        def opener(ref):
            self.opens.append(ref["page_id"])
            return sheets[ref["page_id"]]()
        facts = {"openings": {"t": {"small_opening": {"limit_in": self.limit, "sheet": "S-101.00", "note": "5", "text": "x"}}}} if self.limit else {}
        return M.Ctx(structure=st, sleeves=sl, plumbing=pl, redraw=red, sleeve_sheets=[{"track": "t", "floor": f, "status": "read"} for f in self.sleeve_floors], pages=idx, page_tracks={p["page_id"]: "t" for p in idx}, scales=scales, facts=facts,
                     gated={"structure": st, "sleeves": sl, "plumbing": pl}, result={"floors": []}, open_page=opener if pages else None)


def run(b, **k):
    rows = M.gather(b.ctx(**k), modules=[H])
    return [r for r in rows if r["record_type"] == "clash_more_item"], [r for r in rows if r["record_type"] == "clash_line"]


def kind(items, k):
    return [i for i in items if i["kind"] == k]


def house(n=4, **k):
    """`n` floors and a roof, a stair and an elevator that both plans draw, and one riser that runs through."""
    b = Building([str(i + 1) for i in range(n)] + ["roof"], **k)
    for i, f in enumerate(b.floors):
        b.drawn[f] += [("STAIR", 400, 180), ("ELEV", 620, 180)]
        if i:
            b.openings[f] += [(400, 180, 160, 78)]
        b.openings[f] += [(620, 180, 100, 80)]
        b.holes[f] += [("dcw", 200, 420, 4), ("vent", 212, 420, 6), ("sanitary", 224, 420, 6)]
    return b


def test_a_building_whose_plans_agree_has_no_item_and_says_what_was_compared():
    items, said = run(house())
    assert items == []
    assert {r["kind"] for r in said if r["state"] == "compared"} == {"big_openings", "openings_without_shaft", "holes_floor_to_floor"}


# ── 1. big openings ──────────────────────────────────────────────────────────────────────────────────────────

def test_a_chute_on_every_sleeve_plan_and_on_no_structural_plan_is_one_item():
    b = house()
    for f in b.floors[1:]:
        b.holes[f].append(("duct openings", 660, 430, (28, 28)))
        b.drawn[f].append(("REFUSE", 650, 460))
    items = kind(run(b)[0], "big_openings")
    assert len(items) == 1
    it = items[0]
    assert it["floors"] == ["2", "3", "4", "roof"] and it["status"] == M.FLAG and it["rank"] == M.STRUCTURE
    assert "28 x 28 in" in it["title"] and "refuse" in it["place"].lower() and "S-101 note 5" in it["story"][1]
    assert it["crop"]["page_id"] == "s2" and it["crop"]["hits"]            # cut from the structural plan the hole is missing on


def test_the_same_chute_with_a_structural_opening_over_it_is_not_listed():
    b = house()
    for f in b.floors[1:]:
        b.holes[f].append(("duct openings", 660, 430, (28, 28)))
        b.openings[f].append((660, 430, 34, 34))
        b.drawn[f].append(("CHUTE", 660, 430))
    b.drawn["1"].append(("CHUTE", 660, 430))
    assert run(b)[0] == []


def test_the_printed_limit_decides_and_the_exact_size_is_not_over_it():
    b = house()
    b.holes["2"] += [("duct openings", 660, 430, (16, 12)), ("elec. lines", 150, 180, (20, 12))]
    items = kind(run(b)[0], "big_openings")
    assert len(items) == 1 and "20" in str(items[0]["detail"]) and "16 x 12" not in str(items[0]["detail"]) and "12 x 16" not in str(items[0]["detail"])


def test_with_no_printed_limit_only_large_openings_are_listed_and_the_assumption_is_said():
    b = house(limit=None)
    b.holes["2"] += [("duct openings", 660, 430, (30, 30)), ("duct openings", 150, 180, (20, 12))]
    items, said = run(b)
    items = kind(items, "big_openings")
    assert len(items) == 1 and "30 x 30" in items[0]["title"]
    assert "No size limit was found" in items[0]["story"][1]
    assert any("own choice" in r.get("text", "") for r in said)


def test_ink_the_reader_did_not_take_at_the_place_makes_it_check_on_site():
    b = house()
    b.holes["2"].append(("duct openings", 660, 430, (30, 30)))
    b.struct_ink["2"].append((660, 430, 30, 30))
    items = kind(run(b)[0], "big_openings")
    assert len(items) == 1 and items[0]["status"] == M.SITE and "Check on site" in items[0]["story"][1]


def test_an_opening_half_covered_says_only_part_of_it_is_drawn():
    b = house()
    b.holes["3"].append(("duct openings", 660, 430, (30, 30)))
    b.openings["3"].append((676, 430, 30, 40))
    b.drawn["3"].append(("SHAFT", 676, 430))
    b.drawn["2"].append(("SHAFT", 676, 430))
    items = kind(run(b)[0], "big_openings")
    assert len(items) == 1 and "only part" in items[0]["story"][0]


def test_without_shared_members_the_two_sheets_are_never_called_lined_up():
    b = house()
    b.redraw = False
    b.holes["2"].append(("duct openings", 660, 430, (30, 30)))
    items = kind(run(b)[0], "big_openings")
    assert items and all(i["status"] == M.SITE for i in items)


def test_no_structural_opening_read_anywhere_claims_nothing():
    b = house()
    for f in b.floors:
        b.openings[f] = []
    b.holes["2"].append(("duct openings", 660, 430, (30, 30)))
    items, said = run(b)
    assert kind(items, "big_openings") == []
    assert any(r["kind"] == "big_openings" and r["state"] == "not_compared" for r in said)
    assert not any(r["kind"] == "big_openings" and r["state"] == "compared" for r in said)


def test_which_slab_a_plan_shows_is_read_from_the_set():
    every = ["1", "2", "3", "roof"]
    assert H.shown_slab(["2", "3", "roof"], every) == "own"
    assert H.shown_slab(["1", "2", "3"], every) == "above"
    assert H.shown_slab(["2", "3"], every) is None
    assert H.shown_slab([], every) is None


def test_a_sleeve_plan_of_the_slab_above_is_compared_with_that_slab():
    """The sleeve plans run from the 1st floor to the floor under the roof: each draws the slab over it. The hole on "floor 2" is in slab 3."""
    b = house()
    b.sleeve_floors = ["1", "2", "3", "4"]
    for f in b.floors:
        b.holes[f] = []
    b.holes["2"].append(("duct openings", 660, 430, (30, 30)))
    b.openings["3"].append((660, 430, 34, 34))
    b.drawn["2"].append(("SHAFT", 660, 430))
    b.drawn["3"].append(("SHAFT", 660, 430))
    assert kind(run(b)[0], "big_openings") == []
    b.openings["3"].pop()
    b.openings["2"].append((660, 430, 34, 34))
    got = kind(run(b)[0], "big_openings")
    assert len(got) == 1 and "S-202" in got[0]["sheets"]


def test_a_set_that_does_not_show_which_slab_lists_an_opening_only_when_it_is_on_neither():
    b = house()
    b.sleeve_floors = ["2", "3"]
    b.holes["2"].append(("duct openings", 660, 430, (30, 30)))
    b.openings["3"].append((660, 430, 34, 34))
    b.drawn["2"].append(("SHAFT", 660, 430))
    b.drawn["3"].append(("SHAFT", 660, 430))
    items, said = run(b)
    assert kind(items, "big_openings") == []
    assert any(r["state"] == "not_compared" and "Which slab" in r["what"] for r in said)


# ── 2. structural openings with nothing at them ──────────────────────────────────────────────────────────────

def test_an_opening_with_nothing_drawn_on_the_floor_below_is_listed_with_its_size():
    b = house()
    b.openings["2"].append((650, 430, 124, 22))
    b.drawn["2"].append(("SHAFT", 650, 430))
    items = kind(run(b)[0], "openings_without_shaft")
    assert len(items) == 1
    assert "10 ft 4 in x 22 in" in items[0]["title"] and items[0]["crop"]["page_id"] == "a1" and "A-100" in items[0]["story"][0]


@pytest.mark.parametrize("what", ["SHAFT", "MECH", "CHUTE", "ELEV", "STAIR", "X"])
def test_anything_the_architect_draws_there_explains_the_opening(what):
    b = house()
    b.openings["3"].append((650, 430, 60, 40))
    for f in ("2", "3"):
        b.drawn[f].append((what, 650, 430) if what != "X" else ("X", 650, 430, 60, 40))
    assert kind(run(b)[0], "openings_without_shaft") == []


def test_a_stair_opening_in_the_lowest_slab_is_asked_about_and_an_elevator_pit_is_not():
    b = house()
    b.openings["1"].append((400, 180, 160, 78))
    items = kind(run(b)[0], "openings_without_shaft")
    assert len(items) == 1 and "lowest" in items[0]["title"] and items[0]["floors"] == ["1"]


def test_stairs_that_go_down_from_the_lowest_plan_are_not_called_a_mistake():
    """No cellar plan was read, but the stairs are marked DN, or another trade's sheet names a cellar: a floor below exists."""
    b = house()
    b.openings["1"].append((400, 180, 160, 78))
    b.drawn["1"].append(("DN", 380, 200))
    items, said = run(b)
    assert items == [] and any(r["state"] == "not_compared" and "stair opening" in r["what"] for r in said)
    b = house()
    b.openings["1"].append((400, 180, 160, 78))
    c = b.ctx()
    c.pages.append({"page_id": "m1", "sheet_number": "M-100", "sheet_title": "CELLAR FLOOR PLAN", "discipline": "M"})
    c.page_tracks["m1"] = "t"
    rows = M.gather(c, modules=[H])
    assert not [r for r in rows if r["record_type"] == "clash_more_item"]


def test_an_opening_inside_a_change_cloud_is_one_item_over_its_floors():
    b = house()
    for f in ("2", "3", "4"):
        b.openings[f].append((650, 430, 124, 22))
        b.clouds[f].append((650, 430, 190, 80))
    for f in ("1", "2", "3", "4"):
        b.drawn[f].append(("SHAFT", 650, 430))
    items = kind(run(b)[0], "openings_without_shaft")
    assert len(items) == 1 and items[0]["floors"] == ["2", "3", "4"] and "change cloud" in items[0]["title"]


def test_without_the_plans_openings_are_named_as_not_compared():
    b = house()
    b.openings["2"].append((650, 430, 124, 22))
    items, said = run(b, pages=False)
    assert kind(items, "openings_without_shaft") == []
    assert [r["state"] for r in said if r["kind"] == "openings_without_shaft"] == ["not_compared"]


# ── 3. floor to floor ────────────────────────────────────────────────────────────────────────────────────────

def moved(dx=20.0, n=4, joined=False):
    b = house()
    for i, f in enumerate(b.floors):
        for k in range(n):
            b.holes[f].append(("sanitary" if k % 2 else "dcw", 620 + (dx if i >= 2 else 0), 420 + 14 * k, 6))
    if joined:
        b.runs["2"] += [(620, 420 + 14 * k, 620 + dx, 420 + 14 * k) for k in range(n)]
    return b


def test_a_bathroom_that_moves_is_one_item_and_not_one_per_pipe():
    items = run(moved(20.0))[0]
    assert len(items) == 1
    it = items[0]
    assert it["kind"] == "holes_floor_to_floor" and it["floors"] == ["2", "3"] and it["title"].startswith("4 pipe holes")
    assert "20 in" in it["story"][0] and len(it["crop"]["marks"]) == 4


@pytest.mark.parametrize("dx", [0.0, 3.0, 5.5])
def test_a_move_under_the_limit_is_not_listed(dx):
    assert run(moved(dx))[0] == []


def test_a_drawn_sideways_run_explains_the_move():
    assert run(moved(20.0, joined=True))[0] == []


def test_a_run_that_does_not_reach_the_upper_hole_explains_nothing():
    b = moved(60.0)
    b.runs["2"] += [(620, 420 + 14 * k, 640, 420 + 14 * k) for k in range(4)]
    assert len(run(b)[0]) == 1


def test_a_vent_over_a_drain_continues_and_a_drain_over_a_vent_does_not():
    b = house()
    for f in ("2", "3", "4"):
        b.holes[f] = [h for h in b.holes[f]] + [("sanitary" if f == "2" else "vent", 660, 430, 6)]
    b.holes["roof"].append(("vent", 660, 430, 6))
    b.holes["1"].append(("sanitary", 660, 430, 6))
    assert run(b)[0] == []
    b = house()
    b.holes["1"].append(("vent", 660, 430, 6))
    b.holes["2"].append(("sanitary", 660, 430, 6))
    assert len(kind(run(b)[0], "holes_floor_to_floor")) == 1


def test_a_missing_floor_between_two_plans_is_not_bridged():
    b = moved(20.0)
    b.sleeve_floors = ["1", "2", "4", "roof"]
    items, said = run(b)
    assert kind(items, "holes_floor_to_floor") == []
    assert any(r["state"] == "not_compared" and "between them" in r["why"] for r in said)


def test_two_plans_with_no_shared_members_are_named_as_not_compared():
    b = moved(20.0)
    c = b.ctx()
    c.gated["structure"] = [r for r in c.gated["structure"] if r["element"] != "column"]
    c.redraw = []
    rows = M.gather(c, modules=[H])
    assert not [r for r in rows if r["record_type"] == "clash_more_item" and r["kind"] == "holes_floor_to_floor"]
    assert any(r["record_type"] == "clash_line" and r["state"] == "not_compared" and r["kind"] == "holes_floor_to_floor" for r in rows)


def test_a_regular_grid_that_fits_one_bay_over_as_well_proves_no_line_up():
    grid = [("column", (240.0 * i, 0.0), (12.0, 24.0)) for i in range(12)]
    assert H.shift_between(grid, grid) is None
    odd = [("column", (float(x), float(y)), (12.0, 24.0)) for x, y in COLS]
    assert H.shift_between(odd, [(k, (x + 9, y - 5), s) for k, (x, y), s in odd])["dx"] == pytest.approx(9.0)


# ── the words, and every page closed ─────────────────────────────────────────────────────────────────────────

def test_every_item_asks_in_plain_words_and_names_no_apartment():
    b = moved(20.0)
    b.holes["2"].append(("duct openings", 660, 230, (30, 30)))
    b.openings["2"].append((180, 230, 124, 22))
    b.drawn["1"].append(("APT", 180, 230))
    items = run(b)[0]
    assert len(items) == 3
    for it in items:
        text = " ".join(it["story"])
        assert "Flag for engineer review" in text or "Check on site" in text
        assert len(it["story"]) == 2 and it["floors"] and it["sheets"] and it["crop"]["box"] and "apt" not in it["place"].lower()


def test_the_list_is_the_same_on_a_second_run():
    a, b = moved(20.0), moved(20.0)
    assert [i["id"] for i in run(a)[0]] == [i["id"] for i in run(b)[0]]


@pytest.mark.parametrize("seed", range(60))
def test_random_buildings_list_every_planted_fault_and_nothing_else(seed):
    rnd = random.Random(seed)
    b = house(rnd.randint(3, 7), limit=rnd.choice([10.0, 12.0, 16.0, 18.0]))
    lim, top = b.limit, b.floors
    spots = [(150, 180), (180, 480), (400, 440), (610, 440), (400, 640), (640, 640), (150, 640)]
    rnd.shuffle(spots)
    want = {"big": [], "lack": [], "move": []}
    for x, y in spots:
        f0 = rnd.randrange(1, len(top) - 1)
        f1 = rnd.randrange(f0, len(top))
        fl = top[f0:f1 + 1]
        w, h = rnd.randint(int(lim) + 2, 44), rnd.randint(int(lim) + 2, 44)
        c = rnd.choice(["agree", "small", "missing", "lack", "move", "straight"])
        if c in ("agree", "missing"):
            for f in fl:
                b.holes[f].append(("elec. lines", x, y, (w, h)))
                if c == "agree":
                    b.openings[f].append((x + rnd.uniform(-1, 1), y, w + 4, h + 4))
            for f in top[f0 - 1:f1 + 1]:
                b.drawn[f].append(("SHAFT", x, y))
            if c == "missing":
                want["big"].append((min(w, h) >= H.OWN_ITEM_IN, x, y, fl))
        elif c == "small":
            for f in fl:
                b.holes[f].append(("elec. lines", x, y, (lim, rnd.randint(4, int(lim)))))
        elif c == "lack":
            for f in fl:
                b.openings[f].append((x, y, w, h))
            want["lack"].append((x, y, fl))
        else:
            dx = rnd.choice([-1, 1]) * (rnd.uniform(9, 40) if c == "move" else rnd.uniform(0, 5))
            n = rnd.randint(3, 6)
            for i, f in enumerate(top):
                for k in range(n):
                    b.holes[f].append((("sanitary", "dcw", "gas")[k % 3], x + 13 * k * 0 + (dx if i >= f0 else 0), y - 30 + 13 * k, 4))
            if c == "move":
                want["move"].append((top[f0 - 1], top[f0], n, x + dx, y))
    items, _said = run(b)
    big, lack, move = (kind(items, k) for k in ("big_openings", "openings_without_shaft", "holes_floor_to_floor"))
    own = [w for w in want["big"] if w[0]]
    assert sorted(tuple(i["floors"]) for i in big if "more" not in i["title"] and "floor openings over" not in i["title"] and "floor opening over" not in i["title"]) \
        == sorted(tuple(w[3]) for w in own)
    rest = [i for i in big if "floor openings over" in i["title"] or "floor opening over" in i["title"]]
    assert sum(int(i["title"].split()[0]) for i in rest) == len(want["big"]) - len(own)
    assert sorted(tuple(i["floors"]) for i in lack) == sorted(tuple(w[2]) for w in want["lack"])
    # planted groups that stand near each other on the same two floors are one group: compare the holes, not the groups
    pairs = {}
    for lo, hi, n, *_ in want["move"]:
        pairs[(lo, hi)] = pairs.get((lo, hi), 0) + n
    got = {}
    for i in move:
        got[tuple(i["floors"])] = got.get(tuple(i["floors"]), 0) + len(i["crop"]["marks"])
    assert got == pairs
    assert all(i["status"] == M.FLAG for i in items)
