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
        self.unusable = []                              # sheets that are in the set and gave no row: "s" or "k" + floor
        self.boxes = {f: [] for f in self.floors}       # closed outlines the architect draws: (x, y, w, h)
        self.floor_lines = {f: [] for f in self.floors} # tile, paving: open lines the architect draws ((x0, y0), (x1, y1))
        self.titles = {}                                # floor -> another title on its architect's and structural plan
        self.put_off = {}                               # floor -> how far (in) its sleeve plan was put from its true place
        self.redraw = True
        self.opens = []

    def at(self, f, x, y):
        return x + self.shift[f][0], y + self.shift[f][1]

    def ctx(self, pages=True):
        st, sl, red, pl, idx, sheets, scales = [], [], [], [], [], {}, {}
        for i, f in enumerate(self.floors):
            nm = {"roof": "ROOF PLAN", "cellar": "CELLAR FLOOR PLAN", "mezzanine": "MEZZANINE FLOOR PLAN"}.get(f, f"{f}TH FLOOR PLAN")
            lv = f"FLOOR_{f}" if f.isdigit() else f.upper()
            a = {"page_id": f"a{f}", "sheet_number": f"A-10{i}.00", "sheet_title": nm}
            s, k = {"page_id": f"s{f}", "sheet_number": f"S-20{i}.00", "sheet_title": nm}, {"page_id": f"k{f}", "sheet_number": None, "sheet_title": f"{nm} SLEEVES"}
            idx.append(dict(a, discipline="A"))
            if f in self.struct_floors or "s" + f in self.unusable:
                idx.append(dict(s, discipline="S"))
            if f in self.sleeve_floors or "k" + f in self.unusable:
                idx.append(dict(k, discipline="P"))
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
            arch = [lines(pts(box(*self.at(f, x, y), w, h))) for x, y, w, h in self.boxes[f]]
            arch += [lines(pts([self.at(f, *p) for p in ln]), closed=False) for ln in self.floor_lines[f]]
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
                    X, Y = self.at(f, x + self.put_off.get(f, 0.0), y)
                    fp = {"type": "rect", "polygon": pts(box(X, Y, *size))} if isinstance(size, tuple) else {"type": "circle", "x": X * PPI, "y": Y * PPI, "r": size * PPI / 2}
                    sl.append({"track": "t", "record_type": "sleeve", "floor": f, "system": system, "printed_size_in": list(size) if isinstance(size, tuple) else size,
                               "footprint_arch": fp, "registration": reg, "sheet": k, "a_sheet": a})
            seg = [[*(v for p in ((x0, y0), (x1, y1)) for v in (self.at(f, *p)[0] * PPI, self.at(f, *p)[1] * PPI)), (sy or [None])[0]] for x0, y0, x1, y1, *sy in self.runs[f]]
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


@pytest.mark.parametrize("size", [(30, 60), (14, 60)])
def test_an_opening_the_structure_partly_covers_is_never_said_to_be_missing(size):
    """The app read a structural opening over part of the hole. Title and story say so, for a big opening and for the group of smaller ones."""
    b = house()
    b.holes["3"].append(("duct openings", 660, 430, size))
    b.openings["3"].append((680, 390, 50, 60))
    for f in b.floors:
        b.drawn[f].append(("SHAFT", 680, 390))
    items = kind(run(b)[0], "big_openings")
    assert len(items) == 1 and items[0]["status"] == M.FLAG          # and the ink of the opening it DID read is not "something it could not read"
    text = items[0]["title"] + " " + " ".join(items[0]["story"])
    assert "smaller or in another place" in items[0]["title"] and "not on" not in items[0]["title"]
    assert "none there" not in text and "no opening there" not in text and "could not read" not in text


def test_a_group_with_one_partly_covered_opening_counts_the_two_apart():
    b = house()
    b.holes["3"] += [("duct openings", 660, 430, (14, 60)), ("duct openings", 150, 180, (14, 40))]
    b.openings["3"].append((680, 390, 50, 60))
    for f in b.floors:
        b.drawn[f].append(("SHAFT", 680, 390))
    it, = kind(run(b)[0], "big_openings")
    assert "none at 1 of them" in it["story"][0] and "another place at 1" in it["story"][0] and "or only partly on" in it["title"]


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
    assert H.shown_slab(["2", "3", "roof"]) == "own"
    assert H.shown_slab(["1", "2", "3"]) is None          # no roof plan proves nothing, also when every other floor has one
    assert H.shown_slab(["2", "3"]) is None
    assert H.shown_slab([]) is None


def chute(b, floors, x=660, y=430, size=(30, 30), opened=True, system="duct openings"):
    """An opening on these sleeve plans, on their structural plans too when `opened`, and a shaft on every floor plan."""
    for f in floors:
        b.holes[f].append((system, x, y, size))
        if opened:
            b.openings[f].append((x, y, size[0] + 4, size[1] + 4))
    for f in b.floors:
        b.drawn[f].append(("SHAFT", x, y))


@pytest.mark.parametrize("gone", ["no roof sleeve plan", "no roof structural plan", "roof structural plan refused", "roof sleeve plan refused", "neither"])
def test_a_roof_sheet_that_is_missing_or_unusable_never_turns_the_set_by_one_floor(gone):
    """Every plan draws its own slab and all of them agree. Whatever happens to the roof sheet, nothing is wrong here."""
    b = house()
    chute(b, ["2", "3", "4"])
    if "sleeve" in gone or gone == "neither":
        b.sleeve_floors.remove("roof")
    if "structural" in gone or gone == "neither":
        b.struct_floors.remove("roof")
        b.openings["roof"] = []
    if "refused" in gone:
        b.unusable.append(("s" if "structural" in gone else "k") + "roof")
    items, said = run(b)
    assert items == []
    assert any("Which slab" in str(r.get("what")) for r in said) == ("refused" not in gone)


def test_a_refused_roof_sheet_still_shows_that_the_other_plans_are_of_their_own_slab():
    """The roof structural plan is in the set and gave no row: a missing opening on floor 3 is found, and so is the stair opening at the bottom."""
    b = house()
    chute(b, ["2", "3", "4"])
    b.openings["3"] = [o for o in b.openings["3"] if o[0] != 660]
    b.openings["1"].append((400, 180, 160, 78))
    b.struct_floors.remove("roof")
    b.openings["roof"] = []
    b.unusable.append("sroof")
    items = run(b)[0]
    assert [i["floors"] for i in kind(items, "big_openings")] == [["3"]] and "S-202" in kind(items, "big_openings")[0]["sheets"]
    assert [i["title"] for i in kind(items, "openings_without_shaft")] == ["Stair opening in the lowest floor slab"]


def test_with_no_roof_plan_an_opening_on_neither_slab_is_still_found():
    b = house()
    b.sleeve_floors = ["1", "2", "3", "4"]
    b.holes["2"].append(("duct openings", 660, 430, (30, 30)))
    got = kind(run(b)[0], "big_openings")
    assert len(got) == 1 and {"S-201", "S-202"} <= set(got[0]["sheets"])


def test_a_set_that_does_not_show_which_slab_lists_an_opening_only_when_it_is_on_neither():
    b = house()
    b.sleeve_floors = ["2", "3"]
    b.holes["2"].append(("duct openings", 660, 430, (30, 30)))
    b.holes["3"].append(("duct openings", 660, 430, (30, 30)))
    b.openings["3"].append((660, 430, 34, 34))
    b.drawn["2"].append(("SHAFT", 660, 430))
    b.drawn["3"].append(("SHAFT", 660, 430))
    items, said = run(b)
    assert kind(items, "big_openings") == []
    assert any(r["state"] == "not_compared" and "Which slab" in r["what"] for r in said)


# ── 2. structural openings with nothing at them ──────────────────────────────────────────────────────────────

def test_an_opening_with_nothing_drawn_on_the_two_floors_it_joins_is_listed_with_its_size():
    b = house()
    b.openings["2"].append((650, 430, 124, 22))
    items = kind(run(b)[0], "openings_without_shaft")
    assert len(items) == 1
    assert "10 ft 4 in x 22 in" in items[0]["title"] and items[0]["crop"]["page_id"] == "a1" and "A-100" in items[0]["story"][0] and "A-101" in items[0]["story"][0]


@pytest.mark.parametrize("n", [1, 3])
@pytest.mark.parametrize("what", ["SHAFT", "STAIR", "OPENING"])
def test_a_shaft_that_starts_at_the_slab_is_one_plain_line_and_no_place(what, n):
    b = house()
    for i in range(n):
        b.openings["3"].append((560 + 130 * i, 430, 60, 40))
        b.drawn["3"].append((what, 560 + 130 * i, 430))
    items, said = run(b)
    assert kind(items, "openings_without_shaft") == []
    (line,) = [r for r in said if "one of the two floor plans only" in str(r.get("what"))]
    assert line["what"].startswith(f"{n} floor opening") and "drawn on A-102 and not on A-101" in line["why"]


@pytest.mark.parametrize("what", ["SHAFT", "STAIR", "OPENING"])
def test_an_opening_where_the_floors_own_plan_draws_plain_floor_is_checked_on_site_though_a_shaft_stands_under_it(what):
    b = house()
    b.openings["3"].append((560, 430, 60, 40))
    b.drawn["2"].append((what, 560, 430))
    items, said = run(b)
    (it,) = kind(items, "openings_without_shaft")
    assert it["status"] == M.SITE and "On the 3rd floor plan (A-102) no shaft" in it["story"][0] and "the 2nd floor plan (A-101) draws one" in it["story"][0]
    assert "Check on site: the shaft may end under this slab." in it["story"][1]
    assert not [r for r in said if "one of the two floor plans only" in str(r.get("what"))]


def _with_unread(b, page_id):
    ctx = b.ctx()
    real = ctx.open_page

    def opener(ref):
        if ref["page_id"] == page_id:
            raise ValueError("this sheet does not open")
        return real(ref)
    ctx.open_page = opener
    return [r for r in M.gather(ctx, modules=[H]) if r["record_type"] == "clash_more_item"]


def test_an_opening_the_floors_own_plan_does_not_draw_goes_to_the_engineer_though_the_plan_under_it_was_not_read():
    b = house()
    b.openings["3"].append((560, 430, 60, 40))
    (it,) = kind(_with_unread(b, "a2"), "openings_without_shaft")
    assert it["status"] == M.FLAG and "the 2nd floor plan could not be read there" in it["story"][0] and it["story"][1].endswith(H.FLAG_WORDS)
    b.drawn["3"].append(("SHAFT", 560, 430))
    assert kind(_with_unread(b, "a2"), "openings_without_shaft") == []


def test_one_hole_alone_is_a_mistake_only_where_the_sideways_pipes_could_be_read():
    """A drain hole in one slab, with none under it and none that moved: the pipe may start or turn there, and the plan that would show it was not read."""
    b = house()
    b.holes["3"].append(("sanitary", 560, 430, 4))
    (it,) = kind(run(b)[0], "holes_floor_to_floor")
    assert it["status"] == M.SITE and "could not read any sideways pipe" in it["story"][1] and "the pipe may start or turn under this slab" in it["story"][1]
    b.runs["2"].append((100, 500, 180, 500, "sanitary"))           # the plan was read, and no pipe of it leads there
    (it,) = kind(run(b)[0], "holes_floor_to_floor")
    assert it["status"] == M.FLAG


@pytest.mark.parametrize("what", ["SHAFT", "MECH", "CHUTE", "ELEV", "STAIR", "X"])
def test_anything_the_architect_draws_there_explains_the_opening(what):
    b = house()
    b.openings["3"].append((650, 430, 60, 40))
    for f in ("2", "3"):
        b.drawn[f].append((what, 650, 430) if what != "X" else ("X", 650, 430, 60, 40))
    assert kind(run(b)[0], "openings_without_shaft") == []


@pytest.mark.parametrize("word", ["STAIR", "ELEVATOR", "MECH", "DUCT", "OPENING"])
def test_a_word_beside_an_opening_does_not_explain_it(word):
    """The next shaft's name, 28 in outside the edge: the opening is listed, check on site, and the word is told."""
    b = house()
    b.openings["3"].append((660, 430, 60, 60))
    for f in ("2", "3"):
        b.drawn[f].append((word, 660 + 30 + 28, 430))
    items = kind(run(b)[0], "openings_without_shaft")
    assert len(items) == 1 and items[0]["status"] == M.SITE and f"the word {word} is printed beside it" in items[0]["story"][0]


def test_a_word_in_the_same_walled_space_explains_the_opening():
    """The opening is the well, the name is printed on the landing, and the walls stand round both."""
    b = house()
    b.openings["3"].append((660, 430, 60, 60))
    for f in ("2", "3"):
        b.boxes[f].append((680, 430, 104, 80))
        b.drawn[f].append(("STAIR", 712, 430))
    assert kind(run(b)[0], "openings_without_shaft") == []


@pytest.mark.parametrize("name, listed", [("BATHROOM", 1), ("CLOSET", 1), ("CHUTE", 0), (None, 0)])
def test_the_walls_of_a_room_people_use_are_not_a_shaft(name, listed):
    b = house()
    b.openings["3"].append((660, 430, 60, 60))
    for f in ("2", "3"):
        b.boxes[f].append((660, 430, 72, 74))
        if name:
            b.drawn[f].append((name, 660, 430))
    assert len(kind(run(b)[0], "openings_without_shaft")) == listed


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

def moved(dx=20.0, n=4, joined=False, carries=None):
    b = house()
    for i, f in enumerate(b.floors):
        for k in range(n):
            b.holes[f].append(("sanitary" if k % 2 else "dcw", 620 + (dx if i >= 2 else 0), 420 + 14 * k, 6))
    if joined:
        b.runs["2"] += [(620, 420 + 14 * k, 620 + dx, 420 + 14 * k, carries or ("sanitary" if k % 2 else "cold water")) for k in range(n)]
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


@pytest.mark.parametrize("carries, words", [("gas", "No sideways pipe of their kind"), ("storm", "No sideways pipe of their kind"), (None, "could not read what it carries")])
def test_a_pipe_of_another_kind_that_passes_by_excuses_no_hole(carries, words):
    b = moved(48.0, n=3)
    b.runs["2"].append((560, 434, 760, 434, carries))
    items = run(b)[0]
    assert len(items) == 1 and items[0]["title"].startswith("3 pipe holes") and words in items[0]["story"][1]


def slide(dx, size=(28, 28), system="duct openings", other=None):
    """An opening from floor 1 to the roof that stands `dx` further from floor 3 on, on both plans (`other`: its size there)."""
    b = house()
    for i, f in enumerate(b.floors):
        X, sz = (600 + dx, other or size) if i >= 2 else (600, size)
        b.holes[f].append((system, X, 430, sz))
        b.openings[f].append((X, 430, sz[0] + 4, sz[1] + 4))
        b.drawn[f] += [("SHAFT", 600, 430), ("SHAFT", 600 + dx, 430)]
    return b


@pytest.mark.parametrize("system", ["duct openings", "elec. lines"])
@pytest.mark.parametrize("dx", [7.5, 10, 20, 27, 40, -110])
def test_a_chute_that_moves_is_listed_however_little_or_far(dx, system):
    b = slide(dx, system=system)
    items, said = run(b)
    assert len(items) == 1 and items[0]["floors"] == ["2", "3"] and items[0]["rank"] == M.STRUCTURE and "28 x 28 in" in items[0]["title"]
    assert not any("start" in str(r.get("what")) for r in said)


def test_a_chute_that_starts_again_far_away_is_the_same_chute():
    b = slide(-420)
    items = run(b)[0]
    assert len(items) == 1 and "35 ft" in items[0]["story"][0]


@pytest.mark.parametrize("b", [slide(0), slide(5.5), slide(0, other=(44, 28)), slide(8, other=(44, 28)), slide(0, size=(44, 40), other=(28, 28))])
def test_an_opening_that_stays_or_only_changes_its_size_has_not_moved(b):
    items, said = run(b)
    assert items == [] and not any("start" in str(r.get("what")) for r in said)


def test_an_opening_that_starts_or_stops_is_named_and_not_called_a_mistake():
    b = house()
    for f in ("3", "4", "roof"):
        b.holes[f].append(("duct openings", 660, 430, (14, 14)))
    b.holes["1"].append(("elec. lines", 150, 180, (12, 14)))
    b.holes["2"].append(("elec. lines", 150, 180, (12, 14)))
    items, said = run(b)
    assert items == []
    line, = [r for r in said if "start or stop" in str(r.get("what"))]
    assert line["what"].startswith("2 duct and electrical openings") and "floor 3: 1 starts, none under it on floor 2 (14 x 14 in duct opening)" in line["why"]
    assert "floor 2: 1 stops, none over it on floor 3 (12 x 14 in electrical opening)" in line["why"]


def test_an_opening_that_starts_among_moved_holes_is_not_left_to_look_like_one_that_lines_up():
    """Four pipe holes moved; beside them a duct opening starts and one drain goes straight up. 5 of 6 do not line up."""
    b = moved(20.0)
    for i, f in enumerate(b.floors):
        b.holes[f].append(("sanitary", 650, 440, 4))
        if i >= 2:
            b.holes[f].append(("duct openings", 640, 474, (10, 10)))
    it, = run(b)[0]
    assert it["title"].startswith("5 pipe holes and openings") and "5 of the 6 holes and openings compared here" in it["story"][0]
    assert len(it["crop"]["marks"]) == 5


def test_a_storm_hole_forgotten_in_the_roof_slab_is_one_item():
    b = house()
    for f in b.floors[:-1]:
        b.holes[f].append(("storm", 660, 430, 6))
    items, said = run(b)
    assert len(items) == 1 and items[0]["floors"] == ["4"] and "storm drain hole stops" in items[0]["title"] and items[0]["status"] == M.SITE
    assert items[0]["crop"]["page_id"] == "a4" and len(items[0]["crop"]["marks"]) == 1


def test_a_storm_drain_that_moves_nine_feet_under_the_roof_is_one_place_with_both_ends_in_the_picture():
    b = house()
    for f in b.floors:
        b.holes[f].append(("storm", 660 - (108 if f == "roof" else 0), 430, 6))
    it, = run(b)[0]
    assert it["floors"] == ["4", "roof"] and "9 ft" in it["story"][0] and len(it["crop"]["marks"]) == 1 and len(it["crop"]["runs"]) == 1


def test_a_storm_hole_on_one_floor_alone_is_one_place():
    b = house()
    b.holes["3"].append(("storm", 660, 430, 10))
    it, = run(b)[0]
    assert it["floors"] == ["2", "3"] and "no hole of the kind on the sleeve plan of floor 4" in str(it["detail"])


def test_a_hole_forgotten_in_the_middle_of_a_riser_is_one_place():
    for system, size in (("storm", 6), ("duct openings", (28, 28))):
        b = house()
        for f in b.floors:
            if f != "3":
                b.holes[f].append((system, 660, 430, size))
                b.openings[f] += [(660, 430, 32, 32)] if system != "storm" else []
            b.drawn[f].append(("SHAFT", 660, 430))
        items, said = run(b)
        assert len(items) == 1 and items[0]["floors"] == ["3", "4"]
        assert "there again on the sleeve plan of floor 2, and not on floor 3" in str(items[0]["detail"])
        assert not any("stop" in str(r.get("what")) for r in said)


def test_vent_holes_that_stop_are_counted_and_a_drain_that_stops_is_covered_by_the_words_of_the_check():
    b = house()
    for f in ("1", "2", "3"):
        b.holes[f] += [("vent", 660, 430, 6), ("dcw", 700, 480, 4)]
    items, said = run(b)
    assert items == []
    assert any(r["state"] == "not_compared" and r["what"].startswith("1 vent hole") and "floor 3: 1 stops" in r["why"] for r in said)
    assert any("any other pipe hole that stops is not" in r.get("text", "") for r in said)


def test_a_sleeve_plan_that_is_not_proven_to_line_up_flags_nothing_and_is_not_called_compared():
    """No columns on the sleeve plans, and floor 3's was put 30 in off: its holes only LOOK moved."""
    b = house()
    b.redraw = False
    b.put_off["3"] = 30.0
    items, said = run(b)
    items = kind(items, "holes_floor_to_floor")
    assert items and all(i["status"] == M.SITE and "line-up of the two sleeve plans is not proven" in i["story"][1] for i in items)
    assert not any(r["kind"] == "holes_floor_to_floor" and r["state"] == "compared" for r in said)
    assert sum("not proven how the two plans line up" in str(r.get("why")) for r in said) == 4
    assert not any(r["kind"] == "big_openings" and r["state"] == "compared" for r in said)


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


# ── rows that say too little ─────────────────────────────────────────────────────────────────────────────────

def _no_floor(c):
    c.gated["sleeves"][0]["floor"] = None


def _no_y(c):
    c.gated["sleeves"][0]["footprint_arch"] = {"type": "circle", "x": 100.0, "y": None, "r": 2}


def _nan(c):
    c.gated["sleeves"][0]["footprint_arch"] = {"type": "circle", "x": float("nan"), "y": 5.0, "r": 2}


def _bad_member(c):
    c.gated["structure"][0]["polygon_a"] = [[1.0, None], [2.0, 3.0], [4.0, 5.0]]


@pytest.mark.parametrize("spoil, what", [(_no_floor, "1 hole of the sleeve plans"), (_no_y, "1 hole of the sleeve plans"), (_nan, "1 hole of the sleeve plans"),
                                         (_bad_member, "1 member or opening of the structural plans")])
def test_one_bad_row_is_left_out_and_counted_and_the_checks_go_on(spoil, what):
    b = slide(20)
    c = b.ctx()
    spoil(c)
    rows = M.gather(c, modules=[H])
    items = [r for r in rows if r["record_type"] == "clash_more_item"]
    assert [i["floors"] for i in items if "28 x 28" in i["title"]] == [["2", "3"]]
    # the lost hole stood under one of floor 2: that one is not said to be missing for certain
    assert all(i["status"] == M.SITE and "could not place 1 hole" in i["story"][1] for i in items if i["floors"] == ["1", "2"])
    assert len(items) == (1 if spoil is _bad_member else 2)
    said = [r for r in rows if r["record_type"] == "clash_line"]
    assert {r["kind"] for r in said if r["state"] == "compared"} == {"big_openings", "openings_without_shaft", "holes_floor_to_floor"}
    assert any(r.get("what") == what for r in said)
    assert not any("None" in str(r.get(k) or "") for r in said for k in ("what", "text", "why"))


def test_a_hole_of_an_unknown_kind_under_another_is_not_called_missing():
    b = house()
    for i, f in enumerate(b.floors):
        b.holes[f].append((None if i == 1 else "sanitary", 660, 430, 6))
    items, said = run(b)
    assert items == [] and any(r["state"] == "not_compared" and r["what"].startswith("2 holes from floor to floor") for r in said)


def test_a_structural_opening_that_could_not_be_placed_keeps_a_missing_one_from_being_certain():
    b = house()
    chute(b, ["2", "3"])
    c = b.ctx()
    row = next(r for r in c.gated["structure"] if r["level"] == "FLOOR_3" and r["element"] == "slab_opening" and abs(r["polygon_a"][0][0] / PPI - (643 + 14)) < 2)
    row["polygon_a"] = [[None, 1.0]] * 4
    items = [r for r in M.gather(c, modules=[H]) if r["record_type"] == "clash_more_item"]
    assert len(items) == 1 and items[0]["status"] == M.SITE and "Check on site" in items[0]["story"][1]


def test_a_set_that_cannot_be_read_names_all_three_checks(monkeypatch):
    monkeypatch.setattr(H, "read_floors", lambda *a, **k: 1 / 0)
    items, said = run(house())
    assert items == [] and [r["state"] for r in said] == ["not_compared"] * 3 and all("could not be read" in r["why"] for r in said)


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


@pytest.mark.parametrize("seed", range(60))
def test_random_shafts_and_passing_pipes_list_every_move_and_nothing_else(seed):
    """Openings that stay, move by any distance, change size, start or stop, a roof sheet that may be missing or refused, and pipes of
    every kind drawn past them: a move over the limit is listed on its two floors, all else is not, and what starts or stops is counted."""
    rnd = random.Random(1000 + seed)
    b = house(rnd.randint(4, 7))
    top = b.floors
    lost = rnd.choice(["none", "none", "sroof", "kroof", "s", "k"])
    spots = [(150, 170), (170, 500), (400, 440), (690, 430), (400, 700), (690, 690), (150, 720)]
    rnd.shuffle(spots)
    want, ends = [], 0
    usable = [f for f in top if not (f == "roof" and lost in ("kroof", "k"))]
    for x, y in spots[:rnd.randint(2, 7)]:
        c = rnd.choice(["stay", "move", "grow", "start", "stop", "pipe", "pipe joined", "pipe passed"])
        i0 = rnd.randrange(2, len(top) - 1)
        w, h = rnd.randint(24, 40), rnd.randint(24, 40)
        system = rnd.choice(["duct openings", "elec. lines"])
        d, a = rnd.choice([rnd.uniform(0, 5), rnd.uniform(8, 60)]) if c in ("stay", "move") else 0.0, rnd.choice([0, math.pi / 2, math.pi])
        dx, dy = d * math.cos(a), d * math.sin(a)
        if c.startswith("pipe"):
            k, k_run = rnd.choice([("sanitary", "sanitary"), ("dcw", "cold water"), ("gas", "gas"), ("storm", "storm")])
            dx = rnd.uniform(20, 60)
            for i, f in enumerate(top):
                b.holes[f].append((k, x + (dx if i >= i0 else 0), y, 4))
            run_kind = {"pipe": "", "pipe joined": k_run, "pipe passed": rnd.choice([v for v in ("sanitary", "cold water", "gas", "storm", "vent") if v != k_run])}[c]
            if run_kind:
                b.runs[top[i0 - 1]].append((x, y + 3, x + dx, y + 3, run_kind))
            if c != "pipe joined" and top[i0] in usable:
                want.append((top[i0 - 1], top[i0]))
            continue
        for i, f in enumerate(top):
            if c == "start" and i < i0 or c == "stop" and i >= i0:
                continue
            X, Y = (x + dx, y + dy) if i >= i0 else (x, y)
            size = (w + 12, h + 8) if c == "grow" and i >= i0 else (w, h)
            b.holes[f].append((system, X, Y, size))
            b.openings[f].append((X, Y, size[0] + 4, size[1] + 4))
        for f in top:
            b.drawn[f] += [("SHAFT", x, y), ("SHAFT", x + dx, y + dy)]
        if d > 6.5:
            want += [(top[i0 - 1], top[i0])] if top[i0] in usable else []
        elif c in ("start", "stop"):
            ends += top[i0] in usable
    if lost in ("sroof", "s"):
        b.struct_floors.remove("roof")
        b.openings["roof"] = []
    if lost in ("kroof", "k"):
        b.sleeve_floors.remove("roof")
    if len(lost) > 1 and lost != "none":
        b.unusable.append(lost)
    items, said = run(b)
    got = [tuple(i["floors"]) for i in items for _m in i["crop"]["marks"]]
    assert {i["kind"] for i in items} <= {"holes_floor_to_floor"}
    counted = sum(int(r["what"].split()[0]) for r in said if "between two floors" in str(r.get("what")))
    # an opening that stops and one of the same size that starts elsewhere on the next floor cannot be told from one that moved
    assert sorted(got) == sorted(want) and counted == ends


# ── what the reviewers found when the parts were joined ──────────────────────────────────────────────────────────

def paving(b, f, how, pitch, x0=560, y0=350, x1=760, y1=510):
    if how in ("tile", "stripes"):
        b.floor_lines[f] += [((x0, y0 + k * pitch), (x1, y0 + k * pitch)) for k in range(int((y1 - y0) / pitch) + 1)]
    if how == "tile":
        b.floor_lines[f] += [((x0 + k * pitch, y0), (x0 + k * pitch, y1)) for k in range(int((x1 - x0) / pitch) + 1)]
    if how == "slant":
        n = int((x1 - x0) / pitch)
        b.floor_lines[f] += [((x0 + k * pitch, y0), (x0 + k * pitch + (y1 - y0), y1)) for k in range(-n, n)] + [((x0 + k * pitch, y1), (x0 + k * pitch + (y1 - y0), y0)) for k in range(-n, n)]


@pytest.mark.parametrize("how, pitch", [("tile", 12), ("tile", 24), ("tile", 40), ("slant", 12), ("slant", 20)])
@pytest.mark.parametrize("size", [(60, 60), (48, 36), (30, 30)])
def test_tile_and_paving_prove_no_shaft(how, pitch, size):
    b = house()
    b.openings["3"].append((660, 430, *size))
    for f in ("2", "3"):
        paving(b, f, how, pitch)
    it, = kind(run(b)[0], "openings_without_shaft")
    assert it["status"] in (M.SITE, M.FLAG) and it["floors"] == ["3"]


@pytest.mark.parametrize("size", [(60, 60), (48, 36), (30, 30)])
@pytest.mark.parametrize("proof", ["SHAFT", "X", "box"])
def test_a_real_shaft_on_a_tiled_floor_is_still_a_shaft(size, proof):
    b = house()
    b.openings["3"].append((660, 430, *size))
    for f in ("2", "3"):
        paving(b, f, "tile", 17)
        if proof == "box":
            b.drawn[f].append(("X", 660, 430, *size))
            b.boxes[f].append((660, 430, *size))
        else:
            b.drawn[f].append((proof, 660, 430) if proof != "X" else ("X", 660, 430, *size))
    assert kind(run(b)[0], "openings_without_shaft") == []


def test_a_mezzanine_whose_place_the_set_does_not_show_is_next_to_nothing():
    b = Building(["1", "2", "mezzanine", "3"])
    for f in b.floors:
        b.holes[f] += [("dcw", 200, 420, 4), ("vent", 212, 420, 6)]
    ctx = b.ctx()
    assert H.Building(ctx, "t").order == ["1", "2", "mezzanine", "3"]        # its sheet stands between those of 2 and 3
    ctx.pages = [p for p in ctx.pages if "MEZZ" not in p["sheet_title"]] + [p for p in ctx.pages if "MEZZ" in p["sheet_title"]]
    c = H.Building(ctx, "t")
    assert all(c.adjacent(f, 1) is None for f in c.order)
    said = [r for r in M.gather(ctx, modules=[H]) if r["record_type"] == "clash_line"]
    assert any("mezzanine" in r["why"] and "between which two floors" in r["why"] for r in said if r.get("why"))


@pytest.mark.parametrize("title", ["GROUND FLOOR PLAN", "LOWER LEVEL PLAN", "LOBBY LEVEL PLAN", "LL1 FLOOR PLAN"])
def test_with_a_level_nobody_can_place_no_slab_is_called_the_lowest(title):
    b = house()
    b.openings["1"].append((400, 180, 160, 78))
    assert any("lowest" in i["title"] for i in run(b)[0])
    c = b.ctx()
    c.pages.append({"page_id": "aX", "sheet_number": "A-099", "sheet_title": title, "discipline": "A"})
    c.page_tracks["aX"] = "t"
    rows = M.gather(c, modules=[H])
    assert not [r for r in rows if r["record_type"] == "clash_more_item"]
    assert any("A-099" in str(r.get("why")) and "could not tell which floor" in r["why"] for r in rows)


def test_a_penthouse_nobody_can_place_stands_between_the_last_floor_and_the_roof():
    b = moved(20.0)
    c = b.ctx()
    c.pages.append({"page_id": "aX", "sheet_number": "A-109", "sheet_title": "PENTHOUSE FLOOR PLAN", "discipline": "A"})
    c.page_tracks["aX"] = "t"
    rows = M.gather(c, modules=[H])
    assert H.Building(c, "t").adjacent("4", 1) is None and H.Building(c, "t").adjacent("3", 1) == "4"
    assert any("A-109" in str(r.get("why")) for r in rows) and [r for r in rows if r["record_type"] == "clash_more_item"]


@pytest.mark.parametrize("which", ["k", "s"])
def test_a_plan_of_the_set_that_gave_nothing_is_named_by_its_floor(which):
    b = house()
    (b.sleeve_floors if which == "k" else b.struct_floors).remove("roof")
    b.unusable.append(which + "roof")
    if which == "s":
        b.openings["roof"] = []
    said = run(b)[1]
    assert any(r["state"] == "not_compared" and "the roof" in r["what"] and "could place" in r["why"] for r in said)


@pytest.mark.parametrize("on", ["2", "3"])
def test_a_sideways_pipe_on_either_floors_plan_explains_the_move(on):
    b = moved(20.0)
    b.runs[on] += [(620, 420 + 14 * k, 640, 420 + 14 * k, "sanitary" if k % 2 else "cold water") for k in range(4)]
    assert run(b)[0] == []


def test_a_storm_hole_that_starts_far_from_every_other_is_checked_on_site_and_shows_the_nearest():
    b = house()
    for f in b.floors:
        b.holes[f].append(("storm", 150, 180, 6))
    for f in b.floors[2:]:
        b.holes[f].append(("storm", 660, 430, 6))
    it, = run(b)[0]
    assert it["status"] == M.SITE and "starts on floor 3" in it["title"] and "terrace" not in it["story"][0] and len(it["crop"]["runs"]) == 1


def test_a_duct_turned_by_a_quarter_is_not_said_to_be_nought_inches_away():
    b = slide(0, size=(40, 16), other=(16, 40))
    it, = run(b)[0]
    said = " ".join(it["story"])
    assert "about 0 in" not in said and "turned" in said and "about 12 in" in said


def test_many_drawn_pipes_are_joined_quickly_and_the_same_way():
    import time
    rng = random.Random(5)
    runs = []
    for k in range(3000):
        x, y = rng.uniform(0, 4000), rng.uniform(0, 4000)
        runs.append(("vent", [(x, y), (x + rng.uniform(-60, 60), y + rng.uniform(-60, 60))]))
    chain = [("vent", [(5000 + 40 * k, 100), (5040 + 40 * k, 100)]) for k in range(50)]
    t = time.time()
    p = H._Pipes(runs + chain)
    assert p.joins((5000, 105), (7000, 95)) and not p.joins((5000, 105), (7000, 140))
    assert time.time() - t < 4
