"""Concrete the reader could not read is tested against a thing's whole shape, each thing on its own; every floor with something
to check is named with one status; a dotted line is one row of dots; a circle in a square keeps both shapes."""
from __future__ import annotations

import io
from datetime import datetime, timezone

from openpyxl import load_workbook

from lib import plan_clash as C
from lib import plan_structural_concrete as SC
from tests.test_a_concrete_frame_is_read_from_its_own_geometry import PPI as I, FakePage, _d, rect_path, speckle
from tests.test_clash_concrete_rules import A3, A5, PAGES, REG, sleeve, stack

REG2 = dict(REG, dx=0.0, dy=0.0)
TWO_SCALES = [('3/16"', 1421., 1563., "ltr"), ("=", 1448., 1563., "ltr"), ("1'-0\"", 1473., 1563., "ltr"),
              ('3/4"', 300., 1563., "ltr"), ("=", 320., 1563., "ltr"), ("1'-0\"", 340., 1563., "ltr")]


def fill(x0, y0, x1, y1, step=7.0, kind="tri", s=1.6):
    out, y, r = [], y0 + step / 2, 0
    while y < y1:
        x = x0 + step / 2 + (r % 2) * step / 3
        while x < x1:
            if kind == "tri":
                out.append(_d([("l", (x, y), (x + s, y)), ("l", (x + s, y), (x + s / 2, y + s)), ("l", (x + s / 2, y + s), (x, y))],
                              width=0.12))
            else:
                out.append(_d([("l", (x, y), (x + 0.1, y))], width=0.12))
            x += step
        y, r = y + step, r + 1
    return out


def col(x, y, w=24, h=24, kind="tri", **kw):
    return [rect_path(x, y, x + w * I, y + h * I)] + fill(x, y, x + w * I, y + h * I, kind=kind, **kw)


BASE = col(100, 100) + col(200, 100)
UNREAD = fill(500, 500, 527, 527, step=5.0)          # concrete fill with no outline: cannot be read
COLUMNS_LEFT = BASE


def S_REF(a):
    return {"page_id": "s3" if a is A3 else "s5", "sheet_number": "S-202" if a is A3 else "S-204"}


def go(sheets, stacks=(), sleeves=(), drop=None, pages=PAGES):
    """sheets: [(drawings, levels, arch sheet, words)]. `drop` breaks one step."""
    pairs, rows = [], []
    for dr, levels, a, words in sheets:
        got = SC.read_concrete(FakePage(dr, words=words))
        for e in got["elements"]:
            for lv in levels:
                rows.append({"record_type": "structure", "track": "t", "element": e["element"], "tag": None, "level": lv,
                             "polygon_a": e["polygon"], "attrs": e["attrs"], "a_sheet": dict(a), "s_sheet": S_REF(a),
                             "registration": dict(REG2)})
        pair = {"s": S_REF(a)["sheet_number"], "a": a["sheet_number"], "level": levels[0], "levels": levels,
                "s_sheet": S_REF(a), "a_sheet": dict(a), "registration": dict(REG2), "reader": "concrete",
                "elements": len(got["elements"]),
                "unread_areas": SC.unread_concrete(got["texture_pieces"], got["evidence"]["ppi"], got["elements"])
                + got.get("around_areas", [])}
        if not got["evidence"]["ppi"]:
            pair["unreadable"] = "prints two scales" if got["printed_scales"] > 1 else "prints no scale"
        pairs.append(pair)
    skips = C.skipped_shapes({"t": {"summary": {"pairs": pairs}}})
    stacks, sleeves = list(stacks), list(sleeves)
    if drop == "reads":
        rows, skips = [], []
    elif drop == "structure":
        rows = []
    elif drop == "registration":
        rows = [dict(r, polygon_a=None) for r in rows]
        skips = [dict(k, registration=dict(REG2, usable=False, dx=None, dy=None)) for k in skips]
    elif drop == "pipes_placed":
        stacks = [dict(r, footprint_arch=None) for r in stacks]
    elif drop == "pipes":
        stacks = []
    pages = [dict(p, track="t") for p in pages]
    res = C.check_gated(rows, stacks, pages, sleeves=sleeves, scales={"a3": I, "a5": I}, skips=skips)
    pay = C.route_payload(C.pass_rows(res, project_id="p", company_id=None, now=datetime.now(timezone.utc)))
    return res, pay


def places(pay):
    return [n for n in pay["not_checked"] if n.get("crop")]


def crossing(pay):
    return [n for n in places(pay) if "Crosses it" in n["why"]]


def status(pay):
    return {f["floor"]: (f["status"], f["text"]) for f in pay["floors"]}


L3 = ["FLOOR_3"]


def opening(x0, y0, x1, y1):
    return {"record_type": "sleeve", "track": "t", "floor": "3", "kind": "opening", "system": "duct", "a_sheet": dict(A3),
            "sheet": {"page_id": "sl3", "sheet_number": None}, "registration": dict(REG2),
            "footprint_arch": {"type": "polygon", "polygon": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]], "x": (x0 + x1) / 2,
                               "y": (y0 + y1) / 2, "w": x1 - x0, "h": y1 - y0, "size_confirmed": True}}


def test_the_whole_opening_is_tested_not_its_centre():
    u = fill(600, 500, 627, 527, step=5.0)
    _res, pay = go([(BASE + u, L3, A3, None)], sleeves=[opening(540, 508, 620, 518)])
    assert len(crossing(pay)) == 1 and "duct opening" in crossing(pay)[0]["why"]


def test_an_item_against_a_read_member_never_stops_the_unread_one():
    member = col(470, 500)
    for thing in (dict(stacks=[stack(500, 514, 3.0)]), dict(sleeves=[sleeve(501.5, 514, 4)])):
        res, pay = go([(BASE + member + UNREAD, L3, A3, None)], **thing)
        assert len(crossing(pay)) == 1, thing
    res, pay = go([(BASE + member + UNREAD, L3, A3, None)], stacks=[stack(500, 514, 3.0)])
    assert res["within_tolerance"] + res["flags"] and crossing(pay)


def test_every_unread_area_is_listed_with_a_place_and_a_picture():
    _res, pay = go([(BASE + UNREAD, L3, A3, None)])
    assert len(places(pay)) == 1 and places(pay)[0]["crop"]["box"] and not crossing(pay)
    assert places(pay)[0]["what"].startswith("Concrete the app could not read: floor 3")


def test_a_floor_whose_sheet_prints_two_scales_is_named():
    _res, pay = go([(BASE + col(500, 500), L3, A3, TWO_SCALES), (BASE, ["FLOOR_5"], A5, None)], stacks=[stack(514, 514, 3.0)])
    st = status(pay)
    assert st["3"][0] == "not_checked" and "prints two scales" in st["3"][1]
    wb = load_workbook(io.BytesIO(C.xlsx_bytes(pay, project_name="x", generated="now")))
    assert any("Floor 3: pipes NOT CHECKED" in str(v) for r in wb.worksheets[0].iter_rows(values_only=True) for v in r)


def test_breaking_any_step_still_names_the_floor():
    sheets = [(BASE, L3, A3, None)]
    res, pay = go(sheets, stacks=[stack(514, 514, 3.0)])
    assert status(pay)["3"][0] == "partial" and "checked against columns" in status(pay)["3"][1], status(pay)["3"]   # no beam, no sleeves: its own gaps
    for drop in ("reads", "structure", "registration", "pipes_placed", "pipes"):
        res, pay = go(sheets, stacks=[stack(514, 514, 3.0)], drop=drop)
        st = status(pay)
        assert "3" in st and st["3"][0] == "not_checked" and "NOT CHECKED" in st["3"][1], (drop, st.get("3"))


def test_an_unread_area_makes_the_floor_partly_checked():
    _res, pay = go([(BASE + UNREAD, L3, A3, None)], stacks=[stack(100, 100, 3.0)])
    assert status(pay)["3"][0] == "partial" and "1 concrete area or members not read" in status(pay)["3"][1]


def mixed(x, y):
    return col(x, y) + fill(x, y, x + 24 * I, y + 24 * I, kind="dot", step=6.0)


def test_two_rows_of_dots_are_a_wall():
    for w in (4, 6, 8):
        wall = fill(500, 500, 500 + w * I, 500 + 120 * I, kind="dot", step=2.5)
        _res, pay = go([(mixed(100, 100) + mixed(200, 100) + wall, L3, A3, None)], stacks=[stack(500 + w * I / 2, 560, 3.0)])
        assert len(crossing(pay)) == 1, w


def test_one_row_of_dots_is_a_line():
    line = [_d([("l", (500, y), (500.1, y))], width=0.12) for y in range(500, 620, 3)]
    _res, pay = go([(mixed(100, 100) + mixed(200, 100) + line, L3, A3, None)])
    assert not places(pay)


def ring(cx, cy, r, side):
    import math
    pts = [(cx + r * math.cos(2 * math.pi * k / 32), cy + r * math.sin(2 * math.pi * k / 32)) for k in range(32)]
    return ([rect_path(cx - side / 2, cy - side / 2, cx + side / 2, cy + side / 2)]
            + [_d([("l", pts[k], pts[(k + 1) % 32]) for k in range(32)], width=0.96)]
            + fill(cx - side / 2, cy - side / 2, cx + side / 2, cy + side / 2, step=6.0))


def test_a_circle_in_a_square_keeps_both():
    cx = cy = 500.0
    dr = BASE + ring(cx, cy, 12 * I, 48 * I)
    res, pay = go([(dr, L3, A3, None)], stacks=[stack(cx, cy, 3.0)])
    assert res["flags"] and not [n for n in places(pay) if "round column" in n["why"]]
    res, pay = go([(dr, L3, A3, None)], stacks=[stack(cx + 18 * I, cy + 18 * I, 3.0)])
    assert not res["flags"] and not res["within_tolerance"]
    got = [n for n in places(pay) if "concrete around a round column" in n["why"]]
    assert len(got) == 1 and "sanitary riser" in got[0]["why"]


def cloud(cx, cy, r=14.0, leader=True):
    """A small speckled blob with a curved, irregular outline; `leader` is the line from a note that ends in it."""
    import math
    pts = [(cx + (r + (5 if k % 2 else -2)) * math.cos(2 * math.pi * k / 8),
            cy + (r * 0.7 + (3 if k % 2 else 0)) * math.sin(2 * math.pi * k / 8)) for k in range(8)]
    items = [("c", pts[k], (pts[k][0] + 3, pts[k][1] - 3), (pts[(k + 1) % 8][0] - 3, pts[(k + 1) % 8][1] + 3), pts[(k + 1) % 8])
             for k in range(8)]
    out = [_d(items, width=0.5)] + fill(cx - r * 0.7, cy - r * 0.5, cx + r * 0.7, cy + r * 0.5, step=3.0)
    if leader:
        out.append(_d([("l", (cx - 90, cy - 60), (cx, cy))], width=0.3))
    return out


def test_a_note_symbol_takes_both_an_irregular_outline_and_a_leader():
    _res, pay = go([(BASE + cloud(600, 600), L3, A3, None)])
    assert not places(pay) and not pay["summary"].get("unread_lines")
    _res, pay = go([(BASE + cloud(600, 600, leader=False), L3, A3, None)])
    assert len(places(pay)) == 1
    square = fill(590, 590, 617, 617, step=5.0) + [_d([("l", (500, 540), (600, 600))], width=0.3)]
    _res, pay = go([(BASE + square, L3, A3, None)])
    assert len(places(pay)) == 1                      # a leader alone does not make concrete a note


def test_a_shape_that_only_straddles_a_strip_of_texture_is_no_outline_of_its_own():
    strip = fill(300, 500, 700, 512, step=4.0)
    box = [_d([("l", (400, 505), (460, 505)), ("l", (460, 505), (460, 600)), ("l", (460, 600), (400, 600)),
               ("l", (400, 600), (400, 505))], width=0.2)]
    got = SC.read_concrete(FakePage(BASE + strip + box))
    assert not [k for k in got["skipped"] if k["what"] == "closed outline"]
    assert [k for k in got["skipped"] if k["what"] == "concrete texture"]


def test_the_strip_beside_a_wall_in_one_outline_is_a_wall_with_no_mark():
    y0, y1 = 400.0, 400.0 + 12 * I
    d = BASE + [rect_path(300, y0, 800, y1), rect_path(300, y0, 450, y1)] + fill(300, y0, 800, y1, step=4.0)
    got = SC.read_concrete(FakePage(d))
    walls = [e for e in got["elements"] if e["element"] == "shear_wall"]
    assert len(walls) == 2 and any(e["attrs"].get("no_mark") for e in walls) and not got["unread_areas"]
    d = BASE + [rect_path(300, y0, 800, y1), rect_path(300, y0, 450, y1)] + fill(300, y0, 450, y1, step=4.0)
    got = SC.read_concrete(FakePage(d))
    assert not [e for e in got["elements"] if e["attrs"].get("no_mark")]      # no texture: no wall


def test_a_strip_keeps_its_own_width_beside_a_thinner_wall_and_broken_texture_is_no_wall():
    y0 = 400.0
    d = BASE + [rect_path(300, y0, 800, y0 + 12 * I), rect_path(300, y0, 450, y0 + 10 * I)] \
        + fill(300, y0, 800, y0 + 12 * I, step=4.0)
    got = SC.read_concrete(FakePage(d))
    assert [e for e in got["elements"] if e["attrs"].get("no_mark")]
    d = BASE + [rect_path(300, y0, 800, y0 + 12 * I), rect_path(300, y0, 450, y0 + 12 * I)] \
        + fill(300, y0, 450, y0 + 12 * I, step=4.0) + fill(750, y0, 800, y0 + 12 * I, step=4.0)
    got = SC.read_concrete(FakePage(d))
    assert not [e for e in got["elements"] if e["attrs"].get("no_mark")]


def test_the_end_of_a_long_hatched_band_is_never_a_column_question():
    band = {"what": "hatched area", "why": "x", "box": [430.0, 500.0, 900.0, 512.0]}
    end = {"what": "hatched area", "why": "x", "box": [390.0, 500.0, 430.0, 514.0]}
    lone = {"what": "hatched area", "why": "x", "box": [100.0, 100.0, 140.0, 114.0]}
    got = SC._hatched_ends([band, end, lone], I)
    assert [g["what"] for g in got] == ["hatched area", "end of a hatched wall", "hatched area"]


def test_a_fill_the_app_cannot_name_is_one_style_and_one_question_and_a_symbol_is_neither():
    from lib import plan_fill_styles as F
    x0, y0 = 500.0, 500.0
    hatch = [_d([("l", (x0 + i, y0), (x0, y0 + i))], width=0.12) for i in range(4, 27, 4)]
    hatch += [_d([("l", (x0 + 27, y0 + i), (x0 + i, y0 + 27))], width=0.12) for i in range(0, 27, 4)]
    page = FakePage(hatch)
    got = F.fill_areas(page, I, [], [], SC._ink(page)["segs"], SC._min_area_rect, 2000.0)
    assert len(got) == 1 and "hatching" in got[0]["style"]
    assert F.fill_areas(page, I, [{"polygon": [[x0, y0], [x0 + 27, y0], [x0 + 27, y0 + 27], [x0, y0 + 27]]}], [],
                        SC._ink(page)["segs"], SC._min_area_rect, 2000.0) == []
    arrow = FakePage([_d([("l", (x0, y0), (x0 + 20, y0 + 30)), ("l", (x0 + 20, y0 + 30), (x0, y0 + 30)),
                          ("l", (x0, y0 + 30), (x0, y0))], filled=True)])
    assert F.fill_areas(arrow, I, [], [], SC._ink(arrow)["segs"], SC._min_area_rect, 2000.0) == []
    qs = F.questions([{"track": "t", "s_sheet": {"sheet_number": "S-200.00", "page_id": "p"}, "areas": got},
                      {"track": "t", "s_sheet": {"sheet_number": "S-201.00", "page_id": "q"}, "areas": got}])
    assert len(qs) == 1 and qs[0]["question"] == F.QUESTION and qs[0]["sheets"] == ["S-200", "S-201"]
    assert F.apply_answers(got, {got[0]["style"]: "existing"}) == []
    assert "style" not in F.apply_answers(got, {got[0]["style"]: "concrete"})[0]
    assert F.apply_answers(got, None) == got


def test_a_plumbing_plan_pairs_with_the_compound_plan_that_names_its_level_when_no_plan_is_that_level_alone():
    from lib import plan_stacks as PS
    pg = lambda n, t: {"sheet_number": n, "sheet_title": t, "page_id": n}
    arch = [pg("A-101.00", "FIRST FLOOR PLAN"), pg("A-102.00", "ROOF AND BULKHEAD PLAN")]
    others = [pg("P-101.00", "FIRST FLOOR SANITARY PLAN"), pg("P-102.00", "ROOF SANITARY PLAN")]
    got = PS.pair_by_title_level(others, arch)
    assert {p["sheet_number"]: a["sheet_number"] for p, a, _o in got["pairs"]} == {"P-101.00": "A-101.00", "P-102.00": "A-102.00"}
    got = PS.pair_by_title_level(others, arch + [pg("A-103.00", "ROOF PLAN")])      # the level's own plan comes first
    assert ("P-102.00", "A-102.00") not in [(p["sheet_number"], a["sheet_number"]) for p, a, _o in got["pairs"]]
    got = PS.pair_by_title_level(others + [pg("P-103.00", "BULKHEAD SANITARY PLAN")], arch)
    # one rule for both levels the title names (ruling 2026-12-23): the bulkhead plan is served too
    assert ("P-103.00", "A-102.00") in [(p["sheet_number"], a["sheet_number"]) for p, a, _o in got["pairs"]]


def test_a_hatched_area_is_shown_with_its_own_words_and_a_picture():
    """It is a place with a picture, like unread concrete: never a line the screen cannot read, and never called concrete."""
    row = {"record_type": "clash_not_checked", "what": "Hatched or filled area the app could not identify", "fill_style": "cross-hatching",
           "reason": "Check on site: goes through a hatched area the app could not identify.", "track": "filed", "level": "FLOOR_1",
           "floors_text": "1st floor", "place": "plan A-101", "crosses": ["vent pipe"], "id": "abc", "crop": {"page_id": "a", "box": [0, 0, 1, 1]}}
    summ = {"record_type": "clash_summary", "emit_version": C.EMIT_VERSION, "computed_at": "2026-12-23T00:00:00+00:00", "summary": {}}
    (got,) = [n for n in C.route_payload([row, summ])["not_checked"] if n.get("id") == "abc"]
    assert got["crop"] and got["what"].startswith("Hatched or filled area the app could not identify: 1st floor")
    assert got["why"].startswith("Check on site: goes through a hatched area") and "oncrete" not in got["what"] + got["why"]
