"""One rule for plumbing and structural: a plan titled for two levels serves each of them when no other plan is titled for that
level alone AND the sheet has one plan drawing on it. With two drawings, each serves the level its own caption names."""
from __future__ import annotations

import pytest


def pg(n, t):
    return {"sheet_number": n, "sheet_title": t, "page_id": n}


ARCH = [pg("A-101.00", "FIRST FLOOR PLAN"), pg("A-102.00", "ROOF AND BULKHEAD PLAN")]
ONE = [()]
CAPTIONED = [("ROOF",), ("BULKHEAD",)]


def plumbing(arch, drawings):
    from lib import plan_stacks as PS
    others = [pg("P-101.00", "FIRST FLOOR SANITARY PLAN"), pg("P-102.00", "ROOF SANITARY PLAN"),
              pg("P-103.00", "BULKHEAD SANITARY PLAN")]
    got = PS.pair_by_title_level(others, arch, drawings_of=None if drawings is None else (lambda p: drawings))
    return ({p["sheet_number"]: a["sheet_number"] for p, a, _o in got["pairs"]},
            {p["sheet_number"]: w for p, w in got["refused"]})


def structural(arch, drawings):
    from lib import plan_structural as ST
    pages = [pg("S-101.00", "FIRST FLOOR FRAMING PLAN"), pg("S-102.00", "ROOF FRAMING PLAN"),
             pg("S-103.00", "BULKHEAD FRAMING PLAN")] + arch
    got = ST.pair_by_level(pages, drawings_of=None if drawings is None else (lambda p: drawings))
    return ({p["s"]["sheet_number"]: p["a"]["sheet_number"] for p in got["pairs"]},
            {r["page"]["sheet_number"]: r["reason"] for r in got["refused"]})


@pytest.mark.parametrize("pair,pre", [(plumbing, "P"), (structural, "S")])
def test_one_drawing_serves_both_levels(pair, pre):
    pairs, _ = pair(ARCH, ONE)
    assert pairs == {f"{pre}-101.00": "A-101.00", f"{pre}-102.00": "A-102.00", f"{pre}-103.00": "A-102.00"}


@pytest.mark.parametrize("pair,pre", [(plumbing, "P"), (structural, "S")])
def test_two_drawings_serve_only_the_level_each_caption_names(pair, pre):
    pairs, refused = pair(ARCH, [("ROOF",), ()])
    assert pairs[f"{pre}-102.00"] == "A-102.00" and f"{pre}-103.00" not in pairs
    assert "2 drawings" in refused[f"{pre}-103.00"] and "caption" in refused[f"{pre}-103.00"]
    pairs, _ = pair(ARCH, CAPTIONED)
    assert pairs[f"{pre}-102.00"] == pairs[f"{pre}-103.00"] == "A-102.00"
    pairs, refused = pair(ARCH, [(), ()])
    assert f"{pre}-102.00" not in pairs and f"{pre}-103.00" not in pairs


@pytest.mark.parametrize("pair,pre", [(plumbing, "P"), (structural, "S")])
def test_drawings_that_cannot_be_counted_refuse_it(pair, pre):
    for got in ([], None):
        pairs, refused = pair(ARCH, got) if got is not None else pair(ARCH, [])
        assert f"{pre}-102.00" not in pairs and "could not be counted" in refused[f"{pre}-102.00"]


@pytest.mark.parametrize("pair,pre", [(plumbing, "P"), (structural, "S")])
def test_a_plan_titled_for_the_level_alone_comes_first(pair, pre):
    pairs, _ = pair(ARCH + [pg("A-103.00", "ROOF PLAN")], ONE)
    assert pairs.get(f"{pre}-102.00") != "A-102.00"


def test_on_two_drawings_each_level_is_lined_up_on_its_own_drawing():
    from lib import plan_sheet_kind as K, plan_stacks as PS, plan_structural as ST
    two = [K.Drawing(("BULKHEAD",), (0, 0, 10, 10)), K.Drawing(("ROOF",), (0, 20, 90, 90))]
    others = [pg("P-101.00", "FIRST FLOOR SANITARY PLAN"), pg("P-102.00", "ROOF SANITARY PLAN"),
              pg("P-103.00", "BULKHEAD SANITARY PLAN")]
    got = PS.pair_by_title_level(others, ARCH, drawings_of=lambda p: two)
    views = {p["sheet_number"]: got["views"][id(p)] for p, _a, _o in got["pairs"] if id(p) in got["views"]}
    assert views == {"P-102.00": ((0, 20, 90, 90), [(0, 0, 10, 10)]), "P-103.00": ((0, 0, 10, 10), [(0, 20, 90, 90)])}
    pages = [pg("S-101.00", "FIRST FLOOR FRAMING PLAN"), pg("S-102.00", "ROOF FRAMING PLAN"),
             pg("S-103.00", "BULKHEAD FRAMING PLAN")] + ARCH
    got = ST.pair_by_level(pages, drawings_of=lambda p: two)
    assert {p["s"]["sheet_number"]: p["a_view"][0] for p in got["pairs"] if "a_view" in p} == {"S-102.00": (0, 20, 90, 90), "S-103.00": (0, 0, 10, 10)}


def test_a_framing_plan_refused_for_what_the_plan_draws_is_named(monkeypatch):
    """The page list pairs by the titles alone and calls the sheet used: the reading names it, so no total stands as whole."""
    from lib import plan_set_health as H, plan_sheet_kind as K, plan_structural as ST
    monkeypatch.setattr(K, "drawings_reader", lambda open_page: lambda p: [("ROOF",), ()])
    pages = [pg("S-101.00", "FIRST FLOOR FRAMING PLAN"), pg("S-102.00", "ROOF FRAMING PLAN"),
             pg("S-103.00", "BULKHEAD FRAMING PLAN")] + ARCH

    def open_page(p):
        raise ValueError("not read here")
    out = ST.run_track(pages, open_page, track="filed")
    items = H.unread_list(H.structure_not_read({"filed": out}))
    said = {u["sheet"]: u for u in items}
    assert "caption" in said["S-103.00"]["why"] and "not counted" in said["S-103.00"]["why"] and said["S-103.00"]["quantity"]
    assert sum(u["sheet"] == "S-103.00" for u in items) == 1


def test_a_key_or_a_detail_is_not_a_second_drawing(monkeypatch):
    from types import SimpleNamespace as N
    from lib import plan_scale, plan_sheet_kind as K
    vps = [N(drawing_bbox=(0, 0, 1900, 840), title="ROOF PLAN"), N(drawing_bbox=(0, 900, 680, 1150), title="BULKHEAD PLAN"),
           N(drawing_bbox=(0, 1200, 360, 1300), title=""), N(drawing_bbox=(900, 1200, 1500, 1500), title="PARAPET DETAIL")]
    monkeypatch.setattr(plan_scale, "read_sheet", lambda page: N(viewports=vps))
    assert K.plan_drawings(None) == [("ROOF",), ("BULKHEAD",)]
