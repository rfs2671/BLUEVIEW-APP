"""EVERY PLAN PAGE ENDS AS COMPARED OR AS NAMED WITH A REASON, and every kind of comparison as made or not made. A page is counted from
the set's own index, so a step that drops it cannot make it disappear. Generated rows only."""
from __future__ import annotations

import io
import random
from datetime import datetime, timezone

import pytest

from tests import test_pipes_and_holes_are_matched_one_to_one as T
from lib import plan_clash as C
from lib import plan_clash_concrete as X
from lib import plan_clash_more as M
from lib import plan_clash_pages as P
from lib import plan_stacks as PS


def run(pages, structure=(), plumbing=(), sleeves=(), sheets=(), diffs=(), refusals=(), scales=None):
    tracks = {str(p["page_id"]): "t" for p in pages}
    res = C.check_gated(list(structure), list(plumbing), pages, sleeves=list(sleeves), scales=scales or {"a3": T.PPI, "a4": T.PPI}, sleeve_sheets=list(sheets),
                        page_tracks=tracks, pair_refusals=list(refusals), facts=T.LABELS)
    res["plan_differences"] = list(diffs)
    res["more"] = C.more_checks(res, structure=structure, plumbing=plumbing, sleeves=sleeves, sleeve_sheets=sheets, pages=pages, page_tracks=tracks)
    return res, T.payload(res)


def words(pay):
    return [str(n.get("line") or f"{n['what']}: {n['why']}") for n in pay["not_checked"]]


UNDER = {"page_id": "p0", "sheet_number": "P-100.00", "sheet_title": "PLUMBING - UNDERGROUND PLAN"}


def under(refused=None):
    return {"record_type": "pipe_segments", "track": "t", "level": "BELOW_SLAB", "plumbing_page_id": "p0", "plumbing_sheet": "P-100.00", "a_sheet": dict(T.A3),
            "segments": None, "curves": None, "placement_refused": refused}


def test_the_underground_plan_is_named_with_its_reason():
    why = "registration not usable: the offset (41.2, 340.1) holds 30 anchors; margin 1.06 under 1.30 over the second peak"
    pages = T.PAGES + [UNDER]
    _res, pay = run(pages, T.FAR, T.group(240, 240) + [under(why)], [T.hole(240, 244, "vent")])
    (line,) = [w for w in words(pay) if "P-100" in w]
    assert "in the ground" in line and "could not be lined up" in line and "not compared" in line
    for jargon in ("registration", "anchor", "margin", "peak"):
        assert jargon not in line
    (row,) = [r for r in pay["sheets_compared"] if r["sheet"] == "P-100"]
    assert row["state"] == "not_compared" and row["why"]


def test_what_was_compared_is_said_to_be_and_what_was_not_is_named():
    pages = T.PAGES + [UNDER, {"page_id": "p9", "sheet_number": "P-109", "sheet_title": "ROOF PLUMBING PLAN"}, {"page_id": "d1", "sheet_number": "P-500", "sheet_title": "PLUMBING DETAILS"},
                       {"page_id": "m1", "sheet_number": "M-101", "sheet_title": "THIRD FLOOR MECHANICAL PLAN"}, {"page_id": "f1", "sheet_number": "SP-101", "sheet_title": "THIRD FLOOR SPRINKLER PLAN"}]
    _res, pay = run(pages, T.FAR, T.group(240, 240) + [under()], [T.hole(240, 244, "vent")])
    state = {(r["sheet"] or r["title"]): r["state"] for r in pay["sheets_compared"]}
    assert state["P-103"] == state["S-202"] == state["A-103"] == "compared"
    assert state["P-104"] == state["P-109"] == state["P-100"] == "not_compared"        # nothing was read on them
    assert "P-500" not in state                                                        # no plan: said under the other drawings
    (other,) = [w for w in words(pay) if w.startswith("Other drawings")]
    assert "mechanical" in other and "sprinkler" in other and "plumbing details" in other


def test_a_cover_sheet_is_no_drawing_of_low_voltage():
    pages = T.PAGES + [{"page_id": f"t{i}", "sheet_number": f"T-10{i}.00", "sheet_title": t, "discipline": "GN"}
                       for i, t in enumerate(("COVER SHEET", "TITLE SHEET & PLOT PLAN", "TELEPHONE AND DATA RISER DIAGRAM"))]
    _res, pay = run(pages, T.FAR, T.group(240, 240), [])
    (other,) = [w for w in words(pay) if w.startswith("Other drawings")]
    assert "cover (2 sheets)" in other and "low voltage (1 sheet)" in other


def test_a_page_named_by_another_line_is_not_said_twice():
    pages = [p for p in T.PAGES if p["page_id"] != "a4"] + [{"page_id": "s9", "sheet_number": "S-209", "sheet_title": "BULKHEAD FRAMING PLAN"}]
    ref = [{"track": "t", "sheet": "S-209", "reason": "no architectural plan in this track is titled BULKHEAD (S-209 'BULKHEAD FRAMING PLAN')"}]
    _res, pay = run(pages, T.FAR[:1], T.group(240, 240), [], refusals=ref)
    assert len([w for w in words(pay) if "S-209" in w]) == 1


def test_a_steel_set_names_its_dropped_pages_too():
    steel = T.member("shear_wall", 700, 700, 60, 6)
    steel["attrs"] = {"drawn_as": "at_level"}
    steel["tag"] = "SW 1"
    _res, pay = run(T.PAGES + [UNDER], [steel], T.group(240, 240) + [under("margin 1.06 under 1.30")])
    assert any("P-100" in w for w in words(pay))


@pytest.mark.parametrize("seed", range(25))
def test_random_sets_no_plan_page_is_silent(seed):
    """Whatever was read, refused or dropped: each plumbing, structural, architect and sleeve plan is compared or named, never both."""
    rng = random.Random(seed)
    pages, st, pl, sl, sheets = [], [], [], [], []
    names = {"3": "THIRD", "4": "FOURTH", "5": "FIFTH", "6": "SIXTH"}
    truth, scales = {}, {"a3": None}
    for f, w in names.items():
        if rng.random() < 0.75:
            scales[f"a{f}"] = T.PPI
        a = {"page_id": f"a{f}", "sheet_number": f"A-10{f}", "sheet_title": f"{w} FLOOR PLAN"}
        have = {k: rng.random() < 0.6 for k in ("s", "p", "h")}
        exists = {k: have[k] or rng.random() < 0.7 for k in have}
        pages.append(a)
        if exists["s"]:
            pages.append({"page_id": f"s{f}", "sheet_number": f"S-20{f}", "sheet_title": f"{w} FLOOR FRAMING PLAN"})
        if exists["p"]:
            pages.append({"page_id": f"p{f}", "sheet_number": f"P-10{f}", "sheet_title": f"{w} FLOOR PLUMBING PLAN"})
        if exists["h"]:
            pages.append({"page_id": f"h{f}", "sheet_number": None, "sheet_title": f"{w} FLOOR SLEEVES", "discipline": "other"})
            sheets.append({"record_type": "sleeve_sheet", "track": "t", "floor": f, "status": "read" if have["h"] else "refused", "a_sheet": a,
                           "sheet": {"page_id": f"h{f}", "sheet_title": f"{w} FLOOR SLEEVES"}, "reason": None if have["h"] else "the scale of the plan is not read"})
        put = lambda r: dict(r, a_sheet=dict(a))
        if have["s"]:
            r = put(T.member("column", 300, 300, 20, 20))
            r["s_sheet"] = {"page_id": f"s{f}", "sheet_number": f"S-20{f}"}
            st.append(r)
        if have["p"]:
            pl += [dict(put(T.pipe(240, 240)), plumbing_page_id=f"p{f}", plumbing_sheet=f"P-10{f}")]
        if have["h"]:
            sl.append(dict(put(T.hole(500, 500, "vent")), floor=f, sheet={"page_id": f"h{f}", "sheet_number": None, "sheet_title": f"{w} FLOOR SLEEVES"}))
        n = sum(have.values())
        done = n >= 2 and bool(scales.get(f"a{f}"))           # a floor whose scale cannot be read is never finished
        truth[f"A-10{f}"] = done
        for k, no in (("s", f"S-20{f}"), ("p", f"P-10{f}"), ("h", f"{w} FLOOR SLEEVES")):
            if exists[k]:
                truth[no] = have[k] and done
    if not (st or sl):
        pytest.skip("nothing to compare in this draw")
    rng.shuffle(pages)
    _res, pay = run(pages, st, pl, sl, sheets, scales=scales)
    got = {(r["sheet"] or r["title"]): r for r in pay["sheets_compared"]}
    assert set(got) == set(truth)
    text = " | ".join(words(pay))
    for no, ok in truth.items():
        assert (got[no]["state"] == "compared") == ok, no
        if not ok:
            assert got[no]["why"]
            assert no in text or no.endswith("SLEEVES") and names and "sleeve drawing" in text.lower(), no


# ── the structure against the architect: what it refused reaches the person ───────────────────────────────────────────

def test_every_refusal_of_the_structure_against_architect_check_is_said():
    gone = {"applicable": True, "items": [], "minor": [], "limits": {"A-103": {}}, "not_checked": [
        {"sheet": "A-106.00", "levels": ["ROOF"], "why": "the wall legend has too few swatches to tell a paint apart"},
        {"why": "a round column is not compared with the architect's concrete", "count": 3, "levels": ["FLOOR_3"]}]}
    diffs = X.plan_difference_gaps(gone, "t") + X.plan_compared(gone, T.FAR, "t")
    _res, pay = run(T.PAGES, T.FAR, T.group(240, 240), [], diffs=diffs)
    said = [w for w in words(pay) if w.startswith("Structural plan against the architect's plan")]
    assert len(said) == 2 and "A-106" in said[0] and "3 " in said[1]
    assert "swatches" not in said[0]                                                   # plain words
    assert not any(i.get("status") in ("plan_not_checked", "plan_compared") for i in pay["items"])
    (k,) = pay["comparisons"]
    assert any("architect" in d for d in k["done"])


def test_a_set_whose_check_fails_says_so_and_the_other_set_keeps_its_items(monkeypatch):
    from lib import plan_structure_vs_arch as V
    calls = []

    def check(res, *a, **k):
        calls.append(res["t"])
        if res["t"] == "one":
            raise RuntimeError("no")
        return {"applicable": True, "items": [], "minor": [], "limits": {}, "not_checked": [{"why": "the other set speaks"}]}
    monkeypatch.setattr(V, "check", check)
    monkeypatch.setattr(V, "applicable", lambda rows: rows[0].get("concrete", True))
    got = C.plan_differences({"one": {"t": "one", "rows": [{}]}, "two": {"t": "two", "rows": [{}]}, "three": {"t": "three", "rows": [{"concrete": False}]}},
                             [("one", []), ("two", []), ("three", [])], None)
    assert calls == ["one", "two"]
    assert {g["track"]: g["why"] for g in got} == {"one": "the step that compares them failed, so nothing is said about columns, walls and doors", "two": "the other set speaks",
                                                   "three": "the app could not tell what the columns and walls are made of, so they were not compared with the architect's"}


# ── kinds of comparison, and the other checks' rows ───────────────────────────────────────────────────────────────────

def test_the_kinds_made_are_only_those_that_were_made():
    _res, pay = run(T.PAGES, T.FAR, T.group(240, 240), [])
    (k,) = pay["comparisons"]
    assert any("go up through the floors" in d for d in k["done"])
    assert not any("sideways" in d or "hole" in d or "architect" in d for d in k["done"])
    assert k["not_done"] == list(M.KINDS.values())
    assert any(w.startswith("This check did not compare:") for w in words(pay))


def test_another_check_adds_places_and_takes_its_kind_off_the_list(monkeypatch):
    class Mod:
        __name__ = "a_check"

        @staticmethod
        def clash_more(ctx):
            assert ctx.gated["structure"]
            return {"items": [M.item(kind="exit_width", key=("x",), track="t", floors=["3"], sheets=["A-103"], title="A column in a way out", place="Corridor",
                                     story=["It stands there."], status=M.SITE, rank=M.EXIT, crop=None)],
                    "lines": [M.compared("exit_width", track="t", text="ways out against columns", page_ids=["p4"]),
                              M.not_compared("exit_width", track="t", what="corridors on A-104", why="no wall was read")]}
    monkeypatch.setattr(M, "gather", lambda ctx, modules=(), _g=M.gather: _g(ctx, (Mod,)))
    _res, pay = run(T.PAGES, T.FAR + [T.member("column", 235, 235, 20, 20)], T.group(240, 240), [])
    assert [i["title"] for i in pay["items"]][-1] == "A column in a way out"           # the engineer's own item stays first
    (k,) = pay["comparisons"]
    assert "ways out against columns" in k["done"] and M.KINDS["exit_width"] not in k["not_done"]
    assert "Corridors on A-104: no wall was read." in words(pay)
    assert [r["state"] for r in pay["sheets_compared"] if r["sheet"] == "P-104"] == ["compared"]


def test_the_first_list_is_short_and_the_rest_is_under_more_by_consequence():
    def it(n, rank, status="within_tolerance"):
        return {"floors": ["2"], "status": status, "rank": rank, "title": f"t{n:02d}"}
    items = [it(n, M.OTHER) for n in range(30)] + [it(90, M.EXIT), it(91, M.STRUCTURE, "plan_difference"), it(92, M.OTHER, "flag")]
    got = C._order_items(items)
    first = [i for i in got if not i.get("more")]
    assert len(got) == 33 and len(first) == C.SHOWN_FIRST
    assert {"t90", "t91", "t92"} <= {i["title"] for i in first}
    assert [i["status"] for i in got] == sorted((i["status"] for i in got), key=["flag", "within_tolerance", "plan_difference"].index)
    assert f"{33 - C.SHOWN_FIRST} of these places are under" in C._headline(got)


def test_the_workbook_names_every_drawing():
    openpyxl = pytest.importorskip("openpyxl")
    _res, pay = run(T.PAGES + [UNDER], T.FAR, T.group(240, 240) + [under()], [T.hole(900, 900, "vent")])
    wb = openpyxl.load_workbook(io.BytesIO(C.xlsx_bytes(pay)))
    rows = [[c.value for c in r] for r in wb["Details - Drawings"].iter_rows()]
    assert any(r[0] == "P-100" and r[2] == "Not compared" and r[4] for r in rows)


def test_the_standing_limits_name_no_projects_sheet():
    import re
    assert not re.search(r"\b[A-Z]-\d{3}", repr(C.STANDING_LIMITS) + repr(X.CONCRETE_LIMITS))


# ── the refusal of a plan no architectural plan answers ───────────────────────────────────────────────────────────────

def _pair(p_title, *arch):
    g = lambda n, t: {"page_id": n, "sheet_number": n, "sheet_title": t}
    got = PS.pair_by_title_level([g("P-107", p_title)], [g(n, t) for n, t in arch])
    return got["refused"][0][1]


def test_plans_that_are_there_but_cannot_be_used_are_counted_and_named():
    why = _pair("ROOF PLUMBING PLAN", ("A-101", "FIRST FLOOR PLAN"), ("A-105", "PARTIAL ROOF PLAN"), ("A-106", "ATTIC FLOOR PLAN"), ("A-107", "DEMOLITION ROOF PLAN"))
    assert "0 architectural plans" not in why
    assert "3 architectural plans could not be used" in why and all(n in why for n in ("A-105", "A-106", "A-107"))
    assert "floor 1" in why


def test_two_plans_for_one_floor_are_named_and_not_called_none():
    why = _pair("ROOF PLUMBING PLAN", ("A-105", "ROOF PLAN"), ("A-106", "ROOF PLAN"), ("A-107", "ROOF PLAN"))
    # (the numbers are asked first since the line-up rule: three sheets of one level say that a title may be wrong)
    assert "A-105 and A-106 and A-107 all say ROOF; one title may be wrong" in why and "no architectural plan" not in why


def test_a_later_set_that_uses_the_first_sets_pipes_hears_about_them_too():
    """The second set brings only its architect's plans: the first set's plumbing and structure serve it, and what was not compared of
    them is said for it as well; a drawing of a kind the second set has itself is not."""
    b3 = {"page_id": "b3", "sheet_number": "A-103", "sheet_title": "THIRD FLOOR PLAN"}
    pages = T.PAGES + [UNDER, b3]
    tracks = {str(p["page_id"]): "one" for p in pages}
    tracks["b3"] = "two"
    st = [dict(r, track="one") for r in T.FAR] + [dict(T.FAR[0], track="two", a_sheet=b3)]
    pl = [dict(r, track="one") for r in T.group(240, 240) + [under()]] + [dict(T.pipe(240, 240), track="two", a_sheet=b3)]
    res = C.check_gated(st, pl, pages, scales={"a3": T.PPI, "a4": T.PPI, "b3": T.PPI}, page_tracks=tracks)
    res["more"] = C.more_checks(res, structure=st, plumbing=pl, pages=pages, page_tracks=tracks)
    pay = T.payload(res)
    for t in ("one", "two"):
        mine = [n["line"] for n in pay["not_checked"] if n.get("track") == t and n.get("line")]
        assert len([w for w in mine if "P-100" in w]) == 1, t
        assert [r["state"] for r in pay["sheets_compared"] if r["track"] == t and r["sheet"] == "P-103"] == ["compared"]
    assert {r["sheet"] for r in pay["sheets_compared"] if r["track"] == "two" and r["role"] == "architect"} == {"A-103"}


def test_two_pages_with_one_number_are_told_apart():
    twin = {"page_id": "x3", "sheet_number": "A-103", "sheet_title": "SEVENTH FLOOR PLAN"}
    _res, pay = run(T.PAGES + [twin], T.FAR, T.group(240, 240), [])
    assert any("A-103 (“SEVENTH FLOOR PLAN”)" in w for w in words(pay))


@pytest.mark.parametrize("raw", [
    "registration not usable: the offset (30.4, -58.4) holds 29 anchors", "P-107.00: series P-1xx has no majority offset ({2: 1, 1: 1}); not paired",
    "no shear wall or braced frame is placed on this architectural plan (no structural sheet paired, every frame refused, or every frame drawn below)"])
def test_a_reason_is_in_words_a_superintendent_knows(raw):
    got = P.plain_reason(raw)
    assert got and not any(w in got.lower() for w in ("registration", "offset", "anchor", "series", "paired", "refused"))
