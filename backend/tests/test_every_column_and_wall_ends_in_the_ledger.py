"""Every structural column and wall ends in the ledger, in one state, with its true distance: whatever ink touches the architect's concrete.

Synthetic sheets only. A random sheet holds columns and walls with ticks, letters, leaders, hatch lines and finishes on them, columns drawn against a
wall strip, turned grids and every usual scale; each is drawn a known distance from where the structural plan puts it."""
import math
import os
import random
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from lib import plan_clash_list as PL  # noqa: E402
from lib import plan_member_fit as MF  # noqa: E402
from lib import plan_member_ledger as ML  # noqa: E402
from lib import plan_structure_vs_arch as V  # noqa: E402

CONC, STUD = (0, 0, 0), (253, 245, 200)
#: points per real inch of 1/8", 3/16", 1/4", 3/8" and 1/2" = 1'-0"
SCALES = (0.75, 1.125, 1.5, 2.25, 3.0)


class Page:
    def __init__(self, drawings, words=()):
        self.drawings, self.directed_word_boxes = drawings, list(words)

    def close(self):
        pass


def fill(pts, colour=CONC):
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return {"items": [("l", pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))], "rect": (min(xs), min(ys), max(xs), max(ys)), "layer": "", "filled": True,
            "colour": colour, "width": None}


def rect(x, y, w, h):
    return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]


def bar(x, y, long, thick, deg):
    """A thin filled stroke round (x, y): a tick, a leader, a letter's stroke, a line of a hatch."""
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [(x + a * c - b * s, y + a * s + b * c) for a, b in ((-long / 2, -thick / 2), (long / 2, -thick / 2), (long / 2, thick / 2), (-long / 2, thick / 2))]


def legend():
    d, w = [], []
    for i, (f, t) in enumerate([(CONC, "CONCRETE"), (CONC, "CONCRETE"), (STUD, "STUD"), (STUD, "FRAME")]):
        d.append(fill(rect(-4000, 100 + i * 50, 55, 24), f))
        w.append((t, -3900.0, 104.0 + i * 50, -3847.0, 114.0 + i * 50, "ltr"))
    return d, w


def row(element, poly, level="FLOOR_3", **attrs):
    mr = attrs.pop("size")
    return {"level": level, "element": element, "tag": attrs.pop("tag", None), "polygon_a": [list(p) for p in poly], "polygon_s": [list(p) for p in poly], "placement": "placed",
            "attrs": {"material": "concrete", "drawn_as": "at_level", "thickness_in": float(min(mr)), "length_in": float(max(mr)), **attrs},
            "a_sheet": {"page_id": "A", "sheet_number": "A-004.00", "file_name": "AR"}, "s_sheet": {"page_id": "S", "sheet_number": "S-103.00", "file_name": "ST"}}


def check(rows, polys, ppi, reg=0.4):
    d, w = legend()
    return V.check({"rows": rows, "summary": {"pairs": [{"level": lv, "registration": {"max_in": reg}} for lv in sorted({r["level"] for r in rows})]}},
                   lambda ref: Page(d + [fill(p) for p in polys], w))


def joined(polys):
    from shapely.geometry import LineString, Polygon
    from shapely.ops import unary_union
    out, todo = [], [unary_union([Polygon(p) for p in polys])]
    while todo:
        g = todo.pop()
        if hasattr(g, "geoms"):
            todo += [p for p in g.geoms if p.area > 1e-6]
        elif g.interiors:                                                  # an outline has no hole: the paper inside a ring stays paper, the ring is slit there
            m, r = Polygon(g.interiors[0]).representative_point(), 400
            slits = [LineString([(m.x, m.y), (m.x + r * math.cos(a), m.y + r * math.sin(a))]).buffer(0.01) for a in (0.1 + n * math.pi / 8 for n in range(16))]
            todo.append(g.difference(min(slits, key=lambda q: q.intersection(g).area)))
        elif g.geom_type == "Polygon":
            out.append(list(g.exterior.coords)[:-1])
    return out


class Sheet:
    """Members laid out 220 in apart in inches, then turned and scaled to points."""

    def __init__(self, ppi, turn):
        self.k, self.a, self.rows, self.fills, self.true = ppi, math.radians(turn), [], [], []

    def pt(self, p):
        x, y = p
        return (x * math.cos(self.a) - y * math.sin(self.a)) * self.k, (x * math.sin(self.a) + y * math.cos(self.a)) * self.k

    def add(self, element, struct, arch, size, state, off=None):
        self.rows.append(row(element, [self.pt(p) for p in struct], size=size))
        self.fills += [[self.pt(p) for p in a] for a in arch]
        self.true.append((state, off))

    def run(self):
        return check(self.rows, self.fills, self.k)


def clutter(rng, x, y, w, h):
    """Ink that touches the body (x, y, w, h): dimension ticks at 45 degrees on its corners, a leader, a dimension line, letters, a finish line round it."""
    out = [bar(x + a * w, y + b * h, rng.uniform(5, 11), rng.uniform(0.5, 2.0), rng.choice((45, 135))) for a, b in rng.sample([(0, 0), (1, 0), (0, 1), (1, 1), (0, .5), (1, .4)], 3)]
    out.append(bar(x + w / 2, y + h / 2, w + h + rng.uniform(10, 60), rng.uniform(0.3, 1.2), rng.choice((0, 90, 20, 63))))
    out += [bar(x + w + 2 + 3 * i, y + h / 3, 6, 1.0, 90) for i in range(2)]
    g = rng.choice((1.5, 2.0))                                              # a finish stands off the concrete and the ticks join the two
    out += [rect(x - g - 1, y - g - 1, w + 2 * g + 2, 1), rect(x - g - 1, y - g - 1, 1, h + 2 * g + 2), rect(x + w + g, y - g - 1, 1, h + 2 * g + 2)] if rng.random() < 0.5 else []
    return out


def lines_along(rng, x, y, w, h):
    """The edges of a wall that runs on past the body, drawn on its very faces: each a fill of its own."""
    return [rect(x - 1.0, y - 30, 1.0, h + 55), rect(x + w, y - rng.uniform(0, 20), 1.0, h + 40)] if rng.random() < 0.5 else []


def random_sheet(seed):
    rng = random.Random(seed)
    s = Sheet(SCALES[seed % 5], rng.choice((0, 0, 90, 12.5, 31, 45, 158)))
    lim = V.limits({"max_in": 0.4}, s.k)["shift_in"]

    def shift():
        while True:
            r, a = rng.choice((0.0, rng.uniform(0, 24))), rng.uniform(0, 2 * math.pi)
            if not lim - 0.4 < r < lim + 0.9:
                return r, r * math.cos(a), r * math.sin(a)
    for i in range(8):
        x, y = 220 * (i % 4), 260 * (i // 4)
        w, h = rng.choice(((12, 24), (24, 12), (16, 30), (20, 20), (10, 28), (14, 40)))
        r, dx, dy = shift()
        a = rect(x + dx, y + dy, w, h)
        ink = clutter(rng, x + dx, y + dy, w, h)
        kind = rng.choice(("free", "free", "strip", "gone"))
        if kind == "gone":
            s.add("column", rect(x, y, w, h), [bar(x + 5, y + 5, 40, 1.0, 45)], (w, h), ML.NONE)
            continue
        if kind == "strip":                                                 # against a wall strip along its left side
            t = rng.choice((8, 12))
            ink.append(rect(x + dx - t, y + dy - rng.uniform(20, 60), t, h + rng.uniform(70, 110)))
        s.add("column", rect(x, y, w, h), joined([a] + ink) if rng.random() < 0.6 else [a] + ink + lines_along(rng, x + dx, y + dy, w, h), (w, h), ML.SAME if r <= lim else ML.OFF, r)
    for i in range(4):
        x, y, long = 260 * i, 620, rng.choice((60, 110, 180))
        t = rng.choice((8, 10, 12))
        r = shift()[0] * rng.choice((1, -1))
        horizontal = rng.random() < 0.5
        put = (lambda d, w=long, q=t, x=x, y=y: rect(x, y + d, w, q)) if horizontal else (lambda d, w=long, q=t, x=x, y=y: rect(x + d, y, q, w))
        a = put(r)
        ink = clutter(rng, *a[0], *((long, t) if horizontal else (t, long)))
        s.add("shear_wall", put(0), joined([a] + ink) if rng.random() < 0.6 else [a] + ink, (t, long), ML.SAME if abs(r) <= lim else ML.OFF, abs(r))
    return s, lim


@pytest.mark.parametrize("seed", range(20))
def test_the_true_shift_is_the_stated_shift_whatever_ink_touches_the_concrete(seed):
    s, lim = random_sheet(seed)
    out = s.run()
    mine = [e for e in out["ledger"] if e["state"] != ML.ONLY_ARCH]      # the wall strips beside some of them are concrete only the architect draws
    assert len(mine) == len(s.rows) and out["ledger_missing"] == [] and {e["element"] for e in out["ledger"][len(mine):]} <= {"wall"}
    for n, (e, (state, off)) in enumerate(zip(out["ledger"], s.true)):
        said = (n, e["element"], s.rows[n]["attrs"]["thickness_in"], state, off, {k: e.get(k) for k in ("state", "off_in", "reason", "arch_in")})
        assert e["state"] == state, said
        if state == ML.OFF:
            assert e["off_in"] == pytest.approx(off, abs=1.0), said


def test_dimension_ticks_on_the_architects_column_hide_nothing():
    """The fault this was written for: ticks as thick as a line touch the corners of a black 12x24 column that stands 8.6 in from the structural one."""
    k = 1.5
    pts = lambda p: [(x * k, y * k) for x, y in p]                          # noqa: E731
    wall, col = rect(-12, -100, 12, 300), rect(97, 0, 12, 24)
    ink = [bar(97, 12, 9, 0.7, 135), bar(109, 12, 9, 0.7, 135), bar(109, 4, 9, 0.7, 45), rect(95.5, 0, 1.5, 24)]
    rows = [row("column", pts(rect(105.6, 0, 12, 24)), size=(12, 24), tag="19", level=f"FLOOR_{n}") for n in range(3, 11)] + \
           [row("shear_wall", pts(wall), size=(12, 300), level=f"FLOOR_{n}") for n in range(3, 11)]
    out = check(rows, [pts(p) for p in joined([col] + ink)] + [pts(wall)], k)
    e = out["ledger"][0]
    assert (e["state"], e["off_in"], e["way"]) == (ML.OFF, 8.6, "to the right")
    assert out["minor"] == [] and not [n for n in out["not_checked"] if not n.get("extra")]
    (it,) = [i for i in out["items"] if i["element"] == "column"]
    assert "stands about 9 inches from where the architect draws it" in it["sentence"] and "to the right on the drawing" in it["sentence"]
    assert "8 ft 10 in from the wall beside it on the structural plan and about 8 ft 1 in on the architect's" in it["sentence"]
    assert len(it["floors"]) == 8 and [ML.SAME] * 8 == [q["state"] for q in out["ledger"][8:]]


@pytest.mark.parametrize("ppi", SCALES)
def test_a_line_or_a_tick_is_taken_off_a_body_at_any_angle_and_its_corners_stay(ppi):
    for turn in (0, 17, 45, 80):
        for deg in range(0, 180, 15):
            s = Sheet(ppi, turn)
            polys = [[s.pt(p) for p in q] for q in joined([rect(0, 0, 12, 24), bar(12, 24, 30, 1.0, deg), bar(0, 7, 12, 0.7, deg + 45)])]
            (b,) = MF.bodies_of(polys, ppi)
            m = V.min_rect(b)
            assert (m["short"] / ppi, m["long"] / ppi) == (pytest.approx(12, abs=1.1), pytest.approx(24, abs=1.1)), (turn, deg)
            assert math.dist(m["centre"], s.pt((6, 12))) <= 0.6 * ppi
            got = V._bodies(Page([fill(p) for p in polys]), {CONC}, ppi)               # and what little is left of the line makes no difference
            lim = V.limits({"max_in": 0.4}, ppi)
            assert V.compare_member(row("column", [s.pt(p) for p in rect(0, 0, 12, 24)], size=(12, 24)), got, lim, ppi)["differences"] == ["same"], (turn, deg)


def three(ppi=1.5):
    """Columns that agree, to fix the scale of the sheet."""
    spots = [(600 + 200 * i, 0) for i in range(4)]
    return [row("column", [(x * ppi, y * ppi) for x, y in rect(*p, 12, 24)], size=(12, 24)) for p in spots], [[(x * ppi, y * ppi) for x, y in rect(*p, 12, 24)] for p in spots]


def test_each_state_is_told_and_the_counts_add_up():
    k = 1.5
    P = lambda *r: [(x * k, y * k) for x, y in rect(*r)]                     # noqa: E731
    rows, fills = three()
    cases = [("column", (0, 0, 12, 24), [(0, 0, 18, 24)], ML.SIZE), ("column", (100, 0, 12, 24), [(94, 6, 24, 12)], ML.TURNED), ("column", (200, 0, 12, 24), [], ML.NONE),
             ("column", (300, 0, 12, 24), [(300, -80, 12, 200)], ML.UNTOLD), ("shear_wall", (0, 200, 200, 12), [(0, 200, 200, 8)], ML.SIZE),
             ("shear_wall", (300, 200, 200, 12), [(300, 200, 80, 12), (420, 200, 80, 12)], ML.SIZE), ("shear_wall", (0, 300, 200, 12), [], ML.NONE),
             ("shear_wall", (300, 300, 200, 12), [(300, 307, 200, 12)], ML.OFF)]
    for el, s, a, _st in cases:
        rows.append(row(el, P(*s), size=s[2:]))
        fills += [P(*q) for q in a]
    out = check(rows, fills, k)
    got = [e for e in out["ledger"] if e["state"] != ML.ONLY_ARCH][4:]
    assert [e["state"] for e in got] == [c[3] for c in cases]
    assert all(e["reason"] and e["do"] for e in got)
    assert [e["element"] for e in out["ledger"] if e["state"] == ML.ONLY_ARCH] == ["wall"] * 2   # the wall that runs past the fourth column, above and below it
    c = ML.counts(out["ledger"])
    assert sum(c["column"].values()) == 8 and sum(c["wall"].values()) == 4
    said = ML.words(out["ledger"])
    assert said.startswith("8 columns and 4 pieces of wall, counted on each floor: 4 drawn alike on both plans") and "could not be told" in said
    # one that could not be told is said, with what to do; it is never a small note and never "the same"
    (gap,) = [n for n in out["not_checked"] if not n.get("extra")]
    assert gap["count"] == 1 and "hides where they end" in gap["why"] and gap["do"].startswith("Measure on site")


def test_a_member_nothing_accounts_for_takes_the_word_compared_off_its_sheet(monkeypatch):
    from lib import plan_clash_concrete as X
    rows, fills = three()
    whole = check(rows, fills, 1.5)
    assert X.plan_compared(whole, rows, "t")[0]["page_ids"] == ["A", "S"]
    real = ML.of_member
    monkeypatch.setattr(ML, "key", lambda r: id(r))
    monkeypatch.setattr(ML, "missing", lambda rs, done: [rs[0]] + [r for r in rs if id(r) not in done])
    out = check(rows, fills, 1.5)
    assert real and out["ledger_missing"] == ["A-004.00"] and X.plan_compared(out, rows, "t") == []
    assert any(n["why"] == ML.LEFT_OUT and n["count"] == 1 for n in out["not_checked"])


def test_members_of_a_sheet_that_was_not_compared_are_in_the_ledger_with_the_reason():
    rows, fills = three()
    more = [dict(rows[0], placement="refused", polygon_a=None, level="ROOF"), dict(rows[1], level="ROOF", attrs=dict(rows[1]["attrs"], material="cfs")),
            dict(rows[2], level="ROOF", attrs=dict(rows[2]["attrs"], drawn_as="below"))]
    out = check(rows + more, fills, 1.5)
    assert len(out["ledger"]) == 6 and [e["state"] for e in out["ledger"][4:]] == [ML.UNTOLD] * 2
    assert "lined up" in out["ledger"][4]["reason"] and out["ledger_missing"] == []
    from lib import plan_clash_concrete as X
    lines = [r["line"] for r in X.plan_ledger(out, "t") if r["status"] == "plan_not_checked"]
    assert len(lines) == 2 and all(n.startswith("1 column on S-103, counted on each floor, was not compared with the architect's plan: ") for n in lines)
    assert any("could not be lined up" in n and "Measure on site" in n for n in lines)
    line = X.plan_ledger(out, "t")[-1]["line"]
    assert line.startswith("6 columns, counted on each floor: 4 drawn alike on both plans and 2 could not be told. Alike means to within ") and line.endswith(" is not seen")


def test_a_column_beside_its_neighbour_is_not_the_neighbour():
    """The architect leaves one of two columns out: the one that stands is not taken for both."""
    k = 1.5
    rows, fills = three()
    for x in (0, 26):
        rows.append(row("column", [(a * k, b * k) for a, b in rect(x, 0, 12, 24)], size=(12, 24)))
    out = check(rows, fills + [[(a * k, b * k) for a, b in rect(0, 0, 12, 24)]], k)
    assert [e["state"] for e in out["ledger"][4:]] == [ML.SAME, ML.NONE]


def test_places_moved_are_one_line_with_the_biggest_first_even_in_a_short_list():
    say = lambda fl: "floor " + ", ".join(fl)                                # noqa: E731
    at = lambda n, off: {"id": n, "track": "t", "status": "plan_difference", "sort": "moved", "off_in": off, "title": f"Column {n}", "place": f"p{n}", "floors": ["3"], "story": ["x"]}   # noqa: E731
    got = PL.fold([at("1", 2.0), {"id": "z", "track": "t", "status": "flag", "title": "q", "floors": ["1"]}, at("2", 8.6), at("3", 4.0)], say, 12)
    assert len(got) == 2 and [p["id"] for p in got[0]["places"]] == ["2", "3", "1"] and got[0]["title"].startswith("3 places where the two plans put a column")
    assert PL.fold([at("1", 2.0)], say, 12)[0]["title"] == "Column 1"


def moved_column(ppi=1.5, turn=0.0, by=(8.6, 0)):
    rows, fills = three()
    k = ppi
    rows.append(row("column", [(x * k, y * k) for x, y in rect(100, 200, 12, 24)], size=(12, 24), tag="19"))
    fills.append([(x * k, y * k) for x, y in rect(100 - by[0], 200 - by[1], 12, 24)])
    return rows, check(rows, fills, k)


def test_the_picture_draws_both_outlines_and_names_the_plan_of_each():
    from PIL import Image
    from lib import plan_clash_concrete as X
    rows, out = moved_column()
    (v,) = [q for q in X.plan_difference_views(out, "t") if q["status"] == "plan_difference"]
    assert v["title"] == "Column 19 drawn in another place than the architect shows" and v["sort"] == "moved" and v["off_in"] == 8.6
    assert v["crop"]["plans"] == ["S-103, the structural plan", "A-004, the architect's plan"] and v["crop"]["tint"] and v["crop"]["members"]
    said = {d["label"]: d["value"] for d in v["detail"]}["In the picture"]
    assert said == "The structural plan S-103 draws the red outline; the architect's plan A-004 draws the concrete tinted orange."
    c = dict(v["crop"], box=[0, 0, 200, 400])
    im = X.draw_crop(Image.new("RGB", (600, 1200), "white"), c, 216)
    seen = {im.getpixel((x, y)) for x in range(0, im.width, 1) for y in range(0, im.height, 3)}
    assert (214, 40, 40) in seen and (225, 110, 0) in seen


def test_a_pipe_in_a_column_the_two_plans_put_in_different_places_says_so():
    from types import SimpleNamespace
    from lib import plan_clash as C
    from lib import plan_clash_concrete as X
    rows, out = moved_column()
    member = rows[-1]["polygon_a"]
    ledger = [r for r in X.plan_ledger(out, "t") if r["status"] == "plan_ledger"]
    pipe = {"track": "t", "floor": "3", "scale_pt_per_in": 1.5, "a_sheet": {"page_id": "A"}, "frame": {"polygon_a": member}}
    other = {**pipe, "frame": {"polygon_a": rows[0]["polygon_a"]}}
    more = {"record_type": "clash_more_item", "track": "t", "floors": ["3", "4"], "crop": {"page_id": "A", "member": member}, "story": ["A pipe is there."], "detail": [], "note": ""}
    C._plans_differ_there({"plan_differences": ledger, "flags": [pipe], "within_tolerance": [other]}, [more], SimpleNamespace(scales={"A": 1.5}))
    want = ("The two plans put this column in different places: S-103 draws it about 8.6 in to the right of where A-004 draws it. "
            "The engineer has to say first which is right.")
    assert pipe["plans_differ"] == want and "plans_differ" not in other
    some = want[:1].lower() + want[1:]                                      # the place is on two floors, the plans differ on one of them
    assert more["story"] == [f"A pipe is there. On {C.floors_words(['3'])}: {some}"] and more["detail"][0]["value"] == f"On {C.floors_words(['3'])}: {some}"


def test_a_column_beside_the_corner_of_a_wall_is_not_drawn_rather_than_turned():
    """The architect draws no column; a wall's end of nearly its size stands next to the place."""
    k = 1.5
    rows, fills = three()
    rows.append(row("column", [(x * k, y * k) for x, y in rect(100, 200, 24, 12)], size=(12, 24)))
    fills.append([(x * k, y * k) for x, y in [(60, 100), (98, 100), (98, 198), (88, 198), (88, 110), (60, 110)]])
    out = check(rows, fills, k)
    assert out["ledger"][-1]["state"] == ML.NONE


def test_a_column_turned_by_any_angle_is_told_with_its_angle():
    k = 1.5
    for deg in (20, 60, 90):
        rows, fills = three()
        rows.append(row("column", [(x * k, y * k) for x, y in bar(112, 206, 24, 12, 0)], size=(12, 24)))
        fills.append([(x * k, y * k) for x, y in bar(112, 206, 24, 12, deg)])
        out = check(rows, fills, k)
        assert out["ledger"][-1]["state"] == ML.TURNED, deg
        (it,) = [i for i in out["items"] if i["element"] == "column"]
        assert ("a quarter turn" if deg == 90 else f"about {deg} degrees") in it["sentence"] and " away from" not in it["sentence"]


def test_what_differs_from_floor_to_floor_is_said_floor_by_floor():
    k = 1.5
    d, w = legend()
    rows, polys = [], {}
    for lv, off in ((1, 13), (2, 5), (3, 5)):
        mine, fills = three()
        mine.append(row("column", [(x * k, y * k) for x, y in rect(100, 200, 12, 24)], size=(12, 24)))
        for r in mine:
            rows.append(dict(r, level=f"FLOOR_{lv}", a_sheet={"page_id": f"A{lv}", "sheet_number": f"A-00{lv}", "file_name": "AR"}))
        polys[f"A{lv}"] = fills + [[(x * k, y * k) for x, y in rect(100 + off, 200, 12, 24)]]
    out = V.check({"rows": rows, "summary": {"pairs": [{"level": f"FLOOR_{n}", "registration": {"max_in": 0.4}} for n in (1, 2, 3)]}},
                  lambda ref: Page(d + [fill(p) for p in polys[ref["page_id"]]], w))
    (it,) = [i for i in out["items"] if i["element"] == "column"]
    assert "1st floor: a 12x24 column that stands about 13 inches" in it["sentence"] and "Floors 2 to 3: a 12x24 column that stands about 5 inches" in it["sentence"]
    c = ML.counts(out["ledger"])["column"]
    assert c == {ML.SAME: 12, ML.OFF: 3}

def test_a_small_size_note_never_widens_the_floors_of_a_place_that_matters():
    k = 1.5
    d, w = legend()
    rows, polys = [], {}
    for lv, size in ((1, (24, 24)), (2, (12, 24)), (3, (12, 24))):
        mine, fills = three()
        mine.append(row("column", [(x * k, y * k) for x, y in rect(100, 200, *size)], size=size))
        for r in mine:
            rows.append(dict(r, level=f"FLOOR_{lv}", a_sheet={"page_id": f"A{lv}", "sheet_number": f"A-00{lv}", "file_name": "AR"}))
        polys[f"A{lv}"] = fills + [[(x * k, y * k) for x, y in rect(100, 200, 10, 26)]]
    out = V.check({"rows": rows, "summary": {"pairs": [{"level": f"FLOOR_{n}", "registration": {"max_in": 0.4}} for n in (1, 2, 3)]}},
                  lambda ref: Page(d + [fill(p) for p in polys[ref["page_id"]]], w))
    (it,) = [i for i in out["items"] if i["element"] == "column"]
    assert it["floors"] == ["FLOOR_1"] and [m["floors"] for m in out["minor"]] == [["FLOOR_2", "FLOOR_3"]]


def test_two_columns_that_pass_each_other_by_a_hair_stand_across_from_each_other():
    def space(gap):
        cell = {"line_x": [0.0, 100.0], "y": [0.0, 200.0], "number": "5", "width_in": 100.0, "polygon": []}
        a = [{"polygon": rect(-6, 50, 12, 24), "long_in": 24}, {"polygon": rect(94, 74 + gap, 12, 24), "long_in": 24}]
        s = [rect(-10, 47, 20, 30), rect(90, 71 + gap, 20, 30)]
        return V.parking_spaces({"bodies": a, "stall_cells": [cell]}, s, 1.0)
    assert [space(g)[0]["loss_in"] for g in (-1.0, 0.0, 0.6, 1.5)] == [8.0] * 4


def test_a_column_at_the_very_end_of_the_parking_lines_stands_on_them():
    def loss(end):
        cell = {"line_x": [0.0, 100.0], "y": [0.0, end], "number": "5", "width_in": 100.0, "polygon": []}
        a = [{"polygon": rect(x, 100, 12, 24), "long_in": 24} for x in (-6, 94)]
        return V.parking_spaces({"bodies": a, "stall_cells": [cell]}, [rect(x, 97, 20, 30) for x in (-10, 90)], 1.0)[0]["loss_in"]
    assert [loss(e) for e in (99.99, 100.0, 100.01, 104.0)] == [8.0] * 4
