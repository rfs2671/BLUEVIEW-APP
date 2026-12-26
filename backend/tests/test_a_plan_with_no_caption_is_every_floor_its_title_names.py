"""ONE PLAN, NO CAPTION ON IT, AND A SHEET TITLED FOR SEVERAL FLOORS (2026-12-26).

"PROPOSED 4TH-6TH FLOOR PLAN" is printed in the title block only: the drawing itself carries no caption. The sheet was refused
("0 titled drawing(s) were found") and every one of its floors was missing from the takeoff. It is read once and counted for each
floor its title names (ruling 2026-12-17), when the page PROVES it is one plan: one plan-sized drawing, measured, and no second
floor's name standing in another place on it. Two plans side by side, or one above the other, are never taken for one.

Every page here is made (tests/_generated_plan_set.py).
"""
from __future__ import annotations

import os
import random
import sys
from fractions import Fraction
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

import _generated_plan_set as gen  # noqa: E402
from lib import plan_glyph_pass as GP  # noqa: E402
from lib import plan_sheet_roles as R  # noqa: E402

TITLES = {"PROPOSED 4TH-6TH FLOOR PLAN": ["4", "5", "6"], "9TH - 10TH FLOOR PLAN": ["9", "10"], "2ND THRU 5TH FLOOR PLAN": ["2", "3", "4", "5"],
          "5TH, 6TH AND 7TH FLOOR PLAN": ["5", "6", "7"]}


class Pg(gen.FakePage):
    rotation, _box, frame_refusal, frame_shift = 0, None, None, None


def sheet(seed=1, where="title block", n=14, scale=None, **kw):
    case = gen.scale_sheet(random.Random(seed), paper=scale or Fraction(1, 8), plot_error=kw.pop("plot_error", 0.0), where=where, n_dims=n,
                           style=kw.pop("style", "slash"), extension=True)
    p = case.page
    return Pg(p.width, p.height, p.drawings, p.directed_word_boxes)


def outline(pg, x, y, w, h):
    pg.poly("A-WALL", [(x, y), (x + w, y), (x + w, y + h), (x, y + h)])
    pg.poly("A-WALL", [(x + 6, y + 6), (x + w - 6, y + 6), (x + w - 6, y + h - 6), (x + 6, y + h - 6)])


def row(number, title, page, disc):
    return {"sheet_number": number, "sheet_title": title, "page_number": page, "page_id": f"pg{page}", "file_id": "f1", "file_name": "AR.pdf", "discipline": disc}


def resolve(pages, title, number="A-105.00"):
    """the pass's own reading of the sheets: `pages` one page (an architect's), or {number: page}"""
    pages = pages if isinstance(pages, dict) else {number: pages}
    rows = [row(n, title, k, "AR" if n[0] == "A" else "ME") for k, n in enumerate(pages, 1)]
    out, paired, _f = GP.resolve_arch_only(R.pair_generic(rows), lambda p: pages[str(p.get("printed_sheet_number") or p["sheet_number"]).split(" ")[0]])
    return out, paired


@pytest.mark.parametrize("title", TITLES)
@pytest.mark.parametrize("seed", range(4))
def test_one_measured_plan_is_every_floor_the_title_names(title, seed):
    out, paired = resolve(sheet(seed, style=gen.TICK_STYLES[seed % len(gen.TICK_STYLES)]), title)
    assert [q.get("typical_levels") for q in out] == [TITLES[title]] and not paired["refused"]
    assert R.typical_label(TITLES[title]) in out[0]["sheet_reading"]["why"] and "the sheet's title names them" in out[0]["sheet_reading"]["why"]


def test_a_key_plan_beside_it_changes_nothing():
    pg = sheet()
    outline(pg, 1950, 1250, 150, 90)
    assert [q.get("typical_levels") for q in resolve(pg, "4TH-6TH FLOOR PLAN")[0]] == [["4", "5", "6"]]


@pytest.mark.parametrize("seed", range(12))
def test_two_plans_of_one_size_are_never_one(seed):
    rng = random.Random(seed)
    pg = sheet(seed)
    w, h = 70 * 12 * 0.75, 45 * 12 * 0.75                                   # the made plan at 1/8" = 1'-0", in points
    f = rng.uniform(0.6, 1.3)
    if rng.random() < 0.5:
        outline(pg, 300 + w + rng.uniform(150, 400), 250 + rng.uniform(-40, 200), w * f, h * f)
    else:
        outline(pg, 300 + rng.uniform(-40, 300), 250 + h + rng.uniform(80, 200), w * f, h * f)
    out, paired = resolve(pg, "4TH-6TH FLOOR PLAN")
    assert not out and "of about one size" in paired["refused"][0][1]


@pytest.mark.parametrize("across", [True, False])
def test_two_plans_joined_by_a_line_are_told_by_their_captions(across):
    pg = sheet()
    if across:
        outline(pg, 1000, 250, 630, 405), pg.line("A-GRID", (900, 400), (1100, 400))
        at = ((500, 600), (1200, 600))
    else:
        outline(pg, 300, 700, 630, 405), pg.line("A-GRID", (400, 600), (400, 760))
        at = ((400, 600), (400, 1050))
    for (x, y), f in zip(at, ("4TH FLOOR PLAN", "5TH FLOOR")):
        pg.words(f, x, y)
    out, paired = resolve(pg, "4TH-5TH FLOOR PLAN")
    assert not out and "named in two places" in paired["refused"][0][1]


def test_a_note_that_speaks_of_a_floor_is_no_caption():
    pg = sheet()
    pg.words("STAIR UP TO 5TH FLOOR", 400, 300), pg.words("SEE 4TH FLOOR PLAN FOR RAILING", 700, 560)
    assert [q.get("typical_levels") for q in resolve(pg, "4TH-6TH FLOOR PLAN")[0]] == [["4", "5", "6"]]


@pytest.mark.parametrize("title", ["4TH, 5TH & 6TH FLOOR PLANS", "4TH FLOOR PLAN & 5TH FLOOR PLAN"])
def test_a_title_of_a_plan_for_each_floor_is_refused(title):
    out, paired = resolve(sheet(), title)
    assert not out and paired["refused"]


@pytest.mark.parametrize("kw", [dict(n=0), dict(n=2), dict(plot_error=0.03), dict(where="as noted")])
def test_a_drawing_that_is_not_measured_is_refused(kw):
    out, paired = resolve(sheet(**kw), "4TH-6TH FLOOR PLAN")
    assert not out and "its own dimensions do not prove its scale" in paired["refused"][0][1]


def test_a_mechanical_plan_goes_by_the_architects():
    """a mechanical plan prints few dimensions; the architect's plan of the same floors was proven to be one drawing"""
    bare = sheet(n=0)
    out, paired = resolve({"A-105.00": sheet(), "M-105.00": bare}, "4TH-6TH FLOOR PLAN")
    mine = [q.get("typical_levels") for q in list(out) + list(paired["unpaired_mech"]) + [m for _a, m in paired.get("pairs") or []]
            if str(q.get("sheet_number")).startswith("M")]
    assert not [r for r in paired["refused"] if str(r[0].get("sheet_number")).startswith("M")], paired["refused"]
    assert mine == [["4", "5", "6"]]
    out, paired = resolve({"M-105.00": sheet(n=0)}, "4TH-6TH FLOOR PLAN")
    assert not [q for q in paired["unpaired_mech"] if q.get("typical_levels")]
