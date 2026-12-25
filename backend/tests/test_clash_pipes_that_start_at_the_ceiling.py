"""A circle marked UP at the end of a sideways pipe: over a person's head when the sheet's pipes hang under the ceiling, a pipe in the room when they lie
under the floor. Invented buildings of both sorts, each with its truth: no pipe that stands in a room is ever left out, and the ones at the ceiling are
counted and not listed once the set shows where its sideways pipes hang."""
import json
import os
import random
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from lib import plan_clash_ceiling as CE  # noqa: E402
from lib import plan_clash_more as M  # noqa: E402
from lib import plan_clash_open as OPEN  # noqa: E402
from lib import plan_clash_rooms as R  # noqa: E402
from tests import test_clash_pipes_in_open_floor as O  # noqa: E402

LAYER = "P-SAN"
WALL = [(x, -2.5) for x in (20, 60, 160, 200, 240, 280, 320, 360, 400, 440)] + [(x, 62.5) for x in (20, 60, 100, 140, 240, 270, 350, 380, 410, 440)]
FLOOR = [(x, y) for x in (40, 120, 200, 280, 360, 440) for y in (-50, -90, -130)] + [(x, y) for x in (380, 420, 455) for y in (100, 140, 180)]


class Building:
    def __init__(self, floors=4, drawn_open=True, system="sanitary", lowest=1, **kw):
        self.pages = {f: O.plan(**kw) for f in range(lowest, lowest + floors)}
        self.rows, self.drawn_open, self.system = [], drawn_open, system

    def pipe(self, floor, at, way, tag, **kw):
        p = self.pages[floor]
        note = {"up": "S UP", "down": "S DN", "through": "S UP & DN", "none": None}[way]
        (r,) = O.rows_for(p, [at], page_id=f"P{floor}", sheet=f"P-20{floor}.00", tag_id=tag, tag_system=self.system,
                          notes=(note,) if note else (), pipe_layers=[LAYER], pipe_drawn="open" if way == "down" and self.drawn_open else "closed")
        r.update(kw)
        for d in p.drawings[-4:]:
            d["layer"] = LAYER
        self.rows.append(r)
        return r

    def sideways(self, floor, a, b):
        p = self.pages[floor]
        d = ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5
        u = ((b[0] - a[0]) / d, (b[1] - a[1]) / d)
        p.line((a[0] + 2.0 * u[0], a[1] + 2.0 * u[1]), (b[0] - 2.0 * u[0], b[1] - 2.0 * u[1]), colour=O.BLACK)
        p.drawings[-1]["layer"] = LAYER

    def moves(self, floor, a, b, tag):
        """The pipe goes down at `a` and up at `b`, with a sideways pipe between them."""
        self.pipe(floor, a, "down", tag)
        self.pipe(floor, b, "up", tag)
        self.sideways(floor, a, b)

    def run(self, extra=()):
        pages = [{"page_id": f"P{f}", "sheet_number": f"P-20{f}.00", "sheet_title": f"{R.FO.nth(f).upper()} SANITARY PLAN", "page_number": f} for f in self.pages]
        pages += [{"page_id": f"A{f}", "sheet_number": f"A-10{f}.00", "sheet_title": f"{R.FO.nth(f).upper()} PLAN", "page_number": f} for f in self.pages] + list(extra)
        reg = {"dx": 0.0, "dy": 0.0, "usable": True, "max_in": 0.5}
        rows = [dict(r, arch_page_id="A" + r["plumbing_page_id"][1:], at_arch=list(r["stack_at"]), registration=reg) for r in self.rows]
        ctx = M.Ctx(plumbing=rows, pages=pages, open_page=lambda q: self.pages.get(int(q["page_id"][1:])) if q["page_id"][0] == "P" else None, facts={"labels": {}})
        got = M.gather(ctx, modules=[OPEN])
        text = " ".join(str(l.get(k) or "") for l in got if l["record_type"] == "clash_line" for k in ("what", "text", "why"))
        return [r for r in got if r["record_type"] == "clash_more_item"], text


def hung(floors=4, each=3, rnd=random.Random(1), **kw):
    """The sideways pipes hang under the ceiling of their own sheet: on every floor but the lowest pipes stand in walls and move over at the ceiling."""
    b = Building(floors, **kw)
    lo = min(b.pages)
    truth, places = [], rnd.sample(FLOOR, each * (floors - 1))      # no two floors move a pipe to one place
    for f in list(b.pages)[1:]:
        downs, ups = rnd.sample(WALL, each), [places.pop() for _k in range(each)]
        for k, (a, q) in enumerate(zip(downs, ups)):
            tag = f"S-{f}{k}"
            b.moves(f, a, q, tag)
            b.pipe(f - 1, a, "through" if f - 1 > lo else "up", tag)      # the same pipe on the floor below, in its wall
            truth.append((f, q))
    return b, truth


def under(floors=4, each=3, rnd=random.Random(1), faults=1, **kw):
    """The sideways pipes lie under the floor of their sheet: the pipes going UP stand on it, in walls; `faults` of them stand in a room."""
    b = Building(floors, **kw)
    bad = []
    for f in list(b.pages)[1:]:
        ups, downs = rnd.sample(WALL, each), rnd.sample(WALL + FLOOR, each)
        downs = [d for d in downs if d not in ups] + [w for w in WALL if w not in ups and w not in downs]
        for k in range(each):
            q = ups[k]
            if f == max(b.pages) and k < faults:
                q = FLOOR[(3 * k + 1) % len(FLOOR)]
                bad.append((f, q))
            if q == downs[k]:
                continue
            b.moves(f, downs[k], q, f"S-{f}{k}")
    return b, bad


def spots(b, items):
    out = set()
    for i in items:
        for x, y, _r in i["crop"]["marks"]:
            p = next(iter(b.pages.values()))
            out |= {(int(f), q) for f in i["floors"] for q in FLOOR + WALL if abs(p.at(*q)[0] - x) < 0.5 and abs(p.at(*q)[1] - y) < 0.5}
    return out


def test_the_pipes_at_the_ceiling_are_counted_with_the_reason_and_not_listed():
    b, truth = hung()
    items, text = b.run()
    assert items == []
    assert f"{len(truth)} pipes on" in text and "hung under the ceiling" in text and "not listed" in text and "9 of the 9 places" in text


def test_where_the_sideways_pipes_lie_under_the_floor_the_pipe_in_the_room_stays():
    b, bad = under(faults=2)
    items, text = b.run()
    assert set(bad) <= spots(b, items) and "hung under the ceiling" not in text


def test_a_pipe_the_floor_below_draws_at_the_same_place_stands_in_the_room():
    b, truth = hung()
    f, q = truth[0]
    f2, q2 = truth[-1]
    b.pipe(f2 - 1, q2, "none", None)                              # nobody read its tag or its note
    items, _t = b.run()
    assert (f2, q2) in spots(b, items) and (f, q) not in spots(b, items)


def test_a_pipe_no_sideways_pipe_meets_and_one_that_goes_down_stay():
    b, truth = hung()
    b.pipe(3, (120, -90) if (3, (120, -90)) not in truth else (40, -50), "up", "S-90")
    b.pipe(3, (420, 100) if (3, (420, 100)) not in truth else (455, 180), "down", "S-91")
    items, _t = b.run()
    assert len(spots(b, items)) == 2, spots(b, items)


def test_two_or_three_pipes_prove_no_habit_of_the_office():
    b, truth = hung(floors=2, each=2)
    items, text = b.run()
    assert set(truth) <= spots(b, items) and "hung under" not in text


def test_the_lowest_floor_keeps_its_pipes_when_no_plan_of_the_pipes_under_it_is_in_the_set():
    b, _truth = hung()
    b.pipe(1, (200, -90), "up", "S-77")
    b.pipe(1, (240, 62.5), "down", "S-77")
    b.sideways(1, (240, 62.5), (200, -90))
    items, _t = b.run()
    assert (1, (200, -90)) in spots(b, items)


def test_a_floor_missing_from_the_set_proves_nothing_about_the_one_above_it():
    b, truth = hung()
    b.rows = [r for r in b.rows if r["plumbing_page_id"] != "P2"]
    top = [t for t in truth if t[0] == 3]
    items, _t = b.run()
    assert set(top) <= spots(b, items)


@pytest.mark.parametrize("system,other", [("vent", "sanitary"), ("cold water", "sanitary"), ("sanitary", "storm")])
def test_the_vents_do_not_speak_for_the_drains(system, other):
    b, truth = hung(system=system)
    r = b.pipe(4, (360, -130) if (4, (360, -130)) not in truth else (40, -130), "up", "X-1", tag_system=other)
    b.sideways(4, (360, -130), (400, -2.5))
    b.pipe(3, (200, 62.5), "through", "X-2", tag_system=other)
    items, _t = b.run()
    assert len(items) == 1 and [round(v, 1) for v in items[0]["crop"]["marks"][0][:2]] == [round(v, 1) for v in r["stack_at"]]


@pytest.mark.parametrize("seed", range(30))
def test_no_pipe_that_stands_in_a_room_is_ever_left_out(seed):
    """Buildings of both sorts at random, with pipes added that stand in rooms: every one of those is listed."""
    rnd = random.Random(seed)
    kind = seed % 2
    n, each = rnd.randint(3, 5), rnd.randint(2, 4)
    kw = {"drawn_open": rnd.random() < 0.7, "ppi": rnd.choice((0.75, 1.125, 1.5)), "scale_note": None}
    kw["scale_note"] = {0.75: '1/8"', 1.125: '3/16"', 1.5: '1/4"'}[kw["ppi"]]
    b, some = (hung if kind else under)(n, each, rnd, **kw) if kind else under(n, each, rnd, faults=rnd.randint(1, 2), **kw)
    real = set() if kind else set(some)
    for f in rnd.sample(sorted(b.pages)[1:], 1):
        q = rnd.choice([p for p in FLOOR if p not in {s for _f, s in some}])
        way = rnd.choice(("down", "through", "none")) if kind else "up"
        b.pipe(f, q, way, f"S-{90 + f}")
        b.pipe(f - 1, q, "up" if way != "up" else "none", f"S-{90 + f}")
        real.add((f, q))
    items, text = b.run()
    assert real <= spots(b, items), (seed, real - spots(b, items), text)
    if kind and (n - 1) * each >= 8:
        assert not set(some) & spots(b, items), seed


def test_the_sign_for_down_settles_a_note_with_both_words_only_where_the_set_uses_it():
    row = {"note_ocr": {"right": "4 DN 3 UP"}, "note_lines": []}
    assert R.ocr_way(row) == "unclear" and R.ocr_way(dict(row, _sign="down")) == "down" and R.ocr_way(dict(row, _sign="up")) == "unclear"
    assert R.ocr_said(dict(row, _sign="down")) == ["DN"]
    rows = [{"pipe_drawn": d, "note_ocr": {"right": n}} for d, n in [("closed", "S UP")] * 12 + [("open", "S DN")] * 12]
    assert CE.signs_proven(rows, lambda r: R.way([r]))
    assert not CE.signs_proven(rows + [{"pipe_drawn": "open", "note_ocr": {"right": "S UP"}}] * 5, lambda r: R.way([r]))
    assert not CE.signs_proven([dict(r, pipe_drawn="closed") for r in rows], lambda r: R.way([r]))


def test_the_sentence_is_plain():
    b, _t = hung()
    _i, text = b.run()
    text = text[text.index("every pipe"):text.index("one turns up")]
    assert "  " not in text and "_" not in text and "; ;" not in text, text
    json.dumps(text)
