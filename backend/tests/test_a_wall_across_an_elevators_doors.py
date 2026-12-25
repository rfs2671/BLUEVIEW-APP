"""A concrete wall that runs solid across the doors an architect draws for an elevator is a line of its own, once, over its floors."""
import importlib
import math
import random
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import plan_clash_more as M  # noqa: E402

PPI = 1.5


def _mod():
    try:
        return importlib.import_module("lib.plan_clash_lifts")
    except ImportError as e:
        raise AssertionError(f"no such check: {e}")


def _line(a, b):
    return {"items": [("l", a, b)], "rect": (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])), "colour": (0, 0, 0), "filled": False, "width": .5}


class Plan:
    """An elevator shaft 8 ft wide and 6 ft deep; its front wall is `thick` in, with a gap `gap` in wide; inches, turned and moved onto the sheet."""

    def __init__(self, gap=42.0, thick=10.0, doors=1, back_in=5.0, turn=0.0, at=(800.0, 600.0), gap_drawn=True, ppi=PPI):
        self.at, self.ppi = at, ppi
        self.c, self.s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
        u0, u1 = 48 - gap / 2, 48 + gap / 2
        L = [((0, 0), (0, 72)), ((96, 0), (96, 72)), ((0, 72), (96, 72)), ((-thick, -thick), (-thick, 72 + thick)), ((96 + thick, -thick), (96 + thick, 72 + thick)), ((-thick, 72 + thick), (96 + thick, 72 + thick))]
        if gap_drawn:
            for v in (0, -thick):
                L += [((0 if v == 0 else -thick, v), (u0, v)), ((u1, v), (96 if v == 0 else 96 + thick, v))]
            L += [((u0, -thick), (u0, 0)), ((u1, -thick), (u1, 0))]
            for k in range(doors):
                L.append(((u0, -thick + back_in + k), (u1, -thick + back_in + k)))
        else:
            L += [((0, 0), (96, 0)), ((-thick, -thick), (96 + thick, -thick))]
        L += [((-120, -90), (220, -90))]                                      # the far side of the lobby
        self.drawings = [_line(self.p(*a), self.p(*b)) for a, b in L]
        self.thick, self.word = thick, self.p(48, 36)

    def p(self, u, v):
        return (self.at[0] + (u * self.c - v * self.s) * self.ppi, self.at[1] + (u * self.s + v * self.c) * self.ppi)

    def wall(self, *spans):
        return [[self.p(a, -self.thick), self.p(b, -self.thick), self.p(b, 0), self.p(a, 0)] for a, b in spans]

    def close(self):
        pass


def _run(plan, polys, floors="2", text="ELEVATOR", element="shear_wall", err=1.0, differences=()):
    pages = [{"page_id": f"a{f}", "sheet_number": f"A-10{f}.00", "sheet_title": f"{f} FLOOR PLAN"} for f in floors]
    rows = [{"track": "t", "element": element, "level": f"FLOOR_{f}", "tag": "SW 1", "polygon_a": poly, "a_sheet": pages[n], "s_sheet": {"page_id": f"s{f}", "sheet_number": f"S-10{f}.00"},
             "registration": {"max_in": err, "rms_in": err / 2}, "attrs": {"material": "concrete"}} for n, f in enumerate(floors) for poly in polys]
    ctx = M.Ctx(structure=rows, gated={"structure": rows}, pages=pages, scales={p["page_id"]: plan.ppi for p in pages}, open_page=lambda r: plan,
                facts={"labels": {p["page_id"]: [{"text": text, "x": plan.word[0], "y": plan.word[1]}] for p in pages}}, result={"plan_differences": list(differences)})
    out = _mod().clash_more(ctx)
    return out["items"], out["lines"]


@pytest.mark.parametrize("turn", [0, 90, 180, 31])
@pytest.mark.parametrize("back_in", [2, 5, 8])
def test_a_solid_wall_across_the_doors_is_one_line_over_its_floors(turn, back_in):
    p = Plan(turn=turn, back_in=back_in)
    items, lines = _run(p, p.wall((-10, 106)), floors="234")
    assert len(items) == 1 and items[0]["floors"] == ["2", "3", "4"] and items[0]["status"] == "within_tolerance"
    said = " ".join(items[0]["story"])
    assert "A-102, A-103 and A-104 draw an opening 3 ft 6 in wide" in said and "S-102, S-103 and S-104 draw the concrete wall solid across it" in said
    assert [l["state"] for l in lines] == ["compared"]


@pytest.mark.parametrize("spans", [[(-10, 27), (69, 106)], [(-10, 40), (69, 106)], [(-10, 60)]])
def test_a_wall_with_the_gap_or_a_part_of_it_is_no_line_here(spans):
    p = Plan()
    items, _l = _run(p, p.wall(*spans))
    assert items == []


def test_other_things_are_no_elevator_doors():
    p = Plan()
    whole = p.wall((-10, 106))
    assert _run(p, whole, text="ELEVATOR LOBBY")[0] == [] and _run(p, whole, text="STORAGE")[0] == [] and _run(p, whole, element="beam")[0] == []
    q = Plan(gap_drawn=False)                                               # the floor plan draws the wall solid too
    assert _run(q, whole) == ([], [])
    q = Plan(doors=0)                                                       # a gap with nothing in it: the page does not say it is the elevator's doors
    assert _run(q, whole)[0] == []


def test_an_opening_the_comparison_of_the_two_plans_marks_is_not_said_again():
    p = Plan()
    mark = [p.p(20, -12), p.p(80, -12), p.p(80, 2), p.p(20, 2)]
    told = {"track": "t", "status": "plan_difference", "crop": {"page_id": "a2", "hits": [mark]}}
    assert _run(p, p.wall((-10, 106)), differences=[told])[0] == []


@pytest.mark.parametrize("seed", range(60))
def test_every_solid_front_is_listed_and_no_other(seed):
    R = random.Random(seed)
    ppi = R.choice([0.75, 1.125, 1.5])
    p = Plan(gap=R.uniform(32, 60), thick=R.choice([6, 8, 10, 12, 16]), doors=R.choice([1, 2, 3]), back_in=R.uniform(1.5, 3), turn=R.choice([0, 90, 180, 270, R.uniform(0, 360)]), ppi=ppi)
    solid = R.random() < .5
    g = (p.drawings and R.uniform(32, 60))
    spans = [(-10, 106)] if solid else [(-10, 48 - g / 2), (48 + g / 2, 106)]
    items, _l = _run(p, p.wall(*spans), err=R.uniform(.3, 2.0))
    assert len(items) == int(solid)
