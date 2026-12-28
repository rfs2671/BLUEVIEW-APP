"""A floor's height from a name and an elevation, in whatever brackets and decimals the set prints them, when it is proven.

A set whose sections print 2ND FLOOR <83.25'> was told no level marks with elevations could be read. lib.plan_named_levels reads
them under proof: recurrence on another sheet or a printed dimension, the order of the building, a storey's height, one figure
per floor. Everything here is invented (the repository is public) and generated with its truth: what is stated is right, and a
near miss - a parapet, a curb, a ceiling, a survey spot, an existing level, a misprint, a floor left out - is never a floor.

WRITTEN TO FAIL ON A TREE WITHOUT THE CHANGE by assertion."""
from __future__ import annotations

import asyncio
import os
import random
import sys
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

from lib import plan_deck_height as dh  # noqa: E402
from lib import plan_floor_to_floor as f2f  # noqa: E402
from lib import plan_model3d as M3  # noqa: E402

try:
    from lib import plan_named_levels as nl
except ImportError:
    nl = None


@pytest.fixture(autouse=True)
def _reader():
    assert nl is not None, "a name with an elevation and nothing else is not read"


H, CW = 9.0, 5.0
ORD = ("1ST", "2ND", "3RD", "4TH", "5TH", "6TH", "7TH")
WORDS = ("FIRST", "SECOND", "THIRD", "FOURTH", "FIFTH", "SIXTH", "SEVENTH")


def rec(q, x=0.0, y=0.0, page="s1", sheet="A-300", title="BUILDING SECTION", up=False, box=True):
    w = CW * len(q)
    b = [x, y, x + H, y + w] if up else [x, y, x + w, y + H]
    return {"project_id": "p", "page_id": page, "sheet_number": sheet, "sheet_title": title, "quote": q, "bbox": b if box else None,
            "source": "vector", "record_type": "text"}


def number(pages):
    for rows in pages.values():
        for i, r in enumerate(rows):
            r["ordinal"] = i
    return pages


def elev(ft, style):
    f = f"{ft:.{style['dec']}f}"
    o, c = style["br"]
    return {"plain": f"{o}{f}'{c}", "el": f"EL. {o}{f}'{c}", "elev": f"ELEV.: {o}{f}{c}", "feet": f"{o}{f} FT{c}", "bare": f"{o or '('}{f}{c or ')'}"}[style["how"]]


def style_of(rng):
    return {"dec": rng.choice((2, 2, 3)), "br": rng.choice((("<", ">"), ("(", ")"), ("[", "]"), ("", ""), ("{", "}"))),
            "how": rng.choice(("plain", "plain", "el", "elev", "feet", "bare")), "lay": rng.choice(("one", "one", "beside", "stacked", "before", "elev first"))}


def mark(name, ft, y, style, x=2000.0, **k):
    e = elev(ft, style)
    lay = style["lay"]
    if lay == "one":
        return [rec(f"{name} {e}", x, y, **k)]
    if lay == "elev first" and style["how"] == "plain":
        return [rec(f"{e} {name}", x, y, **k)]
    if lay == "beside":
        return [rec(name, x, y, **k), rec(e, x + CW * len(name) + 7, y, **k)]
    if lay == "before":
        return [rec(e, x - CW * len(e) - 7, y, **k), rec(name, x, y, **k)]
    return [rec(name, x, y, **k), rec(e, x + 4, y + H + 2, **k)]


def building(rng):
    """[(name, token, feet)] bottom up, to the hundredth, each storey a whole number of half inches."""
    n = rng.randint(2, 6)
    words = rng.choice((ORD, WORDS))
    fl = rng.choice(("FLOOR", "FLOOR", "FL.", "FLR", "FLOOR LEVEL"))
    names = [(f"{words[i]} {fl}", f"FLOOR_{i + 1}") for i in range(n)]
    if rng.random() < 0.6:
        names.insert(0, (rng.choice(("CELLAR", "BASEMENT", "CELLAR FLOOR", "PROPOSED CELLAR")), "CELLAR"))
    names.append((rng.choice(("ROOF", "MAIN ROOF", "ROOF LEVEL")), "ROOF"))
    if rng.random() < 0.3:
        names.append(("BULKHEAD", "BULKHEAD"))
    at, out = Fraction(rng.randint(500, 20000), 100), []
    for name, token in names:
        out.append((name, token, at))
        at += Fraction(rng.randint(2 * 84, 2 * 168), 24)
    return out


NOISE = ("T.O. PARAPET", "TOP OF CURB", "CEILING", "T.O. STEEL", "BASE PLANE", "B.O. FOOTING", "WINDOW SILL", "GRADE", "PARAPET", "T/O SLAB", "RIDGE")


def sheet(b, rng, style, page, number_, title, dims=True, noise=True):
    top, k = max(ft for _n, _t, ft in b), dict(page=page, sheet=number_, title=title)
    y = lambda ft: 200.0 + float(top - ft) * 18  # noqa: E731
    rows = []
    for name, _t, ft in b:
        rows += mark(name, float(ft), y(ft), style, **k)
    if dims:
        for (_a, _b, lo), (_c, _d, hi) in zip(b, b[1:]):
            rows.append(rec(f2f.feet_inches(Fraction(round((hi - lo) * 24), 2)).replace("-", rng.choice(("-", " - "))), 1900.0, y((lo + hi) / 2), up=True, **k))
    if noise:
        for name in rng.sample(NOISE, 4):
            ft = float(b[0][2]) + rng.uniform(-6, 90)
            rows += [dict(r) for r in mark(name, ft, y(Fraction(ft)) + 5, style, x=300.0 + 200 * rng.randint(0, 3), **k)]
        rows += [rec(f"{float(ft) + rng.uniform(-3, 3):.2f}", rng.uniform(0, 1500), rng.uniform(0, 900), **k) for _n, _t, ft in b]
        rows += [rec("12'-6\"", rng.uniform(0, 1500), rng.uniform(0, 900), **k), rec("SLOPE 1/4\" PER FT.", 40, 50, **k), rec("BEDROOM", 900, 300, **k)]
    rng.shuffle(rows)
    return rows


def check(got, b):
    """What is stated is the truth; returns how many steps are."""
    if not got:
        return 0
    true, order = {t: ft for _n, t, ft in b}, [t for _n, t, _f in b]
    for iv in got["derived"]["intervals"]:
        assert order.index(iv["to_token"]) == order.index(iv["from_token"]) + 1, iv
        assert abs(iv["inches"] - (true[iv["to_token"]] - true[iv["from_token"]]) * 12) <= Fraction(1, 2), iv
    return len(got["derived"]["intervals"])


# ── the words and the figure ────────────────────────────────────────────────

@pytest.mark.parametrize("name,token", [("1ST FLOOR", "FLOOR_1"), ("Second Floor", "FLOOR_2"), ("3RD FL.", "FLOOR_3"), ("FLOOR 4", "FLOOR_4"), ("12TH FLR LEVEL", "FLOOR_12"),
                                        ("CELLAR", "CELLAR"), ("NEW CELLAR FLOOR", "CELLAR"), ("ROOF", "ROOF"), ("MAIN ROOF", "ROOF"), ("BULKHEAD", "BULKHEAD"), ("MEZZANINE", "MEZZANINE")])
def test_a_floor_is_named_by_these_words(name, token):
    assert nl.floor_of(name) == token and nl.kind_of(name) == "floor"


@pytest.mark.parametrize("name", ["EXIST CELLAR", "EXISTING 1ST FLOOR", "(E) ROOF", "EX. 2ND FLOOR", "ADJACENT ROOF", "ADJ. BUILDING ROOF", "T.O. ROOF", "TOP OF ROOF", "ROOF PARAPET", "T.O.B.",
                                  "TOB", "2ND FLOOR CEILING", "FLOOR SLOPE", "FLOOR DRAIN", "ROOF DRAIN", "1ST FLOOR WINDOW SILL", "CURB", "BASE PLANE", "GRADE", "T.O. PARAPET", "ELEVATOR PIT",
                                  "ELEVATOR BULKHEAD ROOF", "2ND FLOOR STEEL", "TOP OF SLAB", "FINISHED FLOOR", "FLOOR", "1ST & 2ND FLOOR", "STAIR B ROOF", "FLOOR 99", "SIDEWALK", "P.EL.", "NEIGHBOR'S ROOF"])
def test_and_by_no_other(name):
    assert nl.floor_of(name) is None and nl.kind_of(name) != "floor"


@pytest.mark.parametrize("text,name,ft", [("1ST FLOOR <71.25'>", "1ST FLOOR", "71.25"), ("ROOF (117.5)", "ROOF", "117.5"), ("ROOF [117.166']", "ROOF", "117.166"), ("2ND FLOOR EL. 84.25", "2ND FLOOR", "84.25"),
                                          ("2ND FLOOR ELEV: 84.25'", "2ND FLOOR", "84.25"), ("4TH FLOOR<106.25'>", "4TH FLOOR", "106.25"), ("<84.25'> 2ND FLOOR", "2ND FLOOR", "84.25"), ("<84.25'>", "", "84.25"),
                                          ("CELLAR -8.25'", "CELLAR", "-8.25"), ("ROOF\n<117.25'>", "ROOF", "117.25"), ("ROOF <117.25'> 45' - 8 1/2\"", "ROOF", "117.25"), ("2ND FLOOR +12'-6\"", "2ND FLOOR", "12.5")])
def test_an_elevation_is_read_in_any_brackets(text, name, ft):
    got = nl.read_mark(text)
    assert got and got[0] == name and got[1][0] == Fraction(ft)


@pytest.mark.parametrize("text", ["2ND FLOOR 12'-6\"", "2ND FLOOR 84.25", "2ND FLOOR <84.25)", "2ND FLOOR (84.25", "2ND FLOOR 84'", "ROOF 1/4\" PER FT", "2ND FLOOR 1250.5 SF", "2ND FLOOR AREA = 84.25", "ROOF 12'-14\"", "2ND FLOOR", "84.25"])
def test_what_is_no_elevation_is_none(text):
    assert nl.read_mark(text) is None


# ── generated buildings ─────────────────────────────────────────────────────

def test_a_building_is_read_in_every_format_it_is_printed_in():
    rng = random.Random(27)
    for i in range(300):
        b, style = building(rng), style_of(rng)
        pages = {"s1": sheet(b, rng, style, "s1", "A-300", "BUILDING SECTION A", dims=rng.random() < 0.5),
                 "e1": sheet(b, rng, style_of(rng), "e1", "A-200", "FRONT ELEVATION", dims=False)}
        got = nl.levels(number(pages))
        assert check(got, b) == len(b) - 1, (i, style, b, got and got["derived"])
        assert got["derived"]["why"] is None and got["section"]["sheet_number"] == "A-300"
        assert [lv["token"] for lv in got["derived"]["levels"]] == [t for _n, t, _f in b]


def test_a_section_printed_once_is_proven_by_its_dimensions_and_not_without():
    rng = random.Random(5)
    for i in range(120):
        b, style = building(rng), style_of(rng)
        assert check(nl.levels(number({"s1": sheet(b, rng, style, "s1", "A-300", "SECTION", dims=True)})), b) == len(b) - 1, (i, style, b)
        got = nl.levels(number({"s1": sheet(b, rng, style, "s1", "A-300", "SECTION", dims=False, noise=False)}))
        assert got["derived"]["intervals"] == [] and "printed once" in got["derived"]["why"], got["derived"]


def test_a_misprint_is_never_a_height():
    """One elevation of one sheet is off by a foot or more, or two are exchanged: no figure that leans on it is stated."""
    rng, refused, both = random.Random(11), 0, 0
    for i in range(300):
        b = building(rng)
        wrong, k = list(b), rng.randrange(len(b))
        how = rng.choice(("off", "exchanged", "digit"))
        if how == "exchanged":
            j = (k + 1) % len(b)
            wrong[k], wrong[j] = (*b[k][:2], b[j][2]), (*b[j][:2], b[k][2])
        else:
            wrong[k] = (*b[k][:2], b[k][2] + rng.choice((-1, 1)) * (Fraction(rng.randint(100, 900), 100) if how == "off" else 10))
        pages = {"s1": sheet(wrong, rng, style_of(rng), "s1", "A-300", "SECTION A", dims=False, noise=False)}
        for r in sheet(b, rng, {"dec": 2, "br": ("<", ">"), "how": "plain", "lay": "one"}, "s1", "A-300", "SECTION A", dims=True, noise=False):
            if r["bbox"][3] - r["bbox"][1] > r["bbox"][2] - r["bbox"][0]:
                pages["s1"].append(r)                             # the dimensions are right
        if rng.random() < 0.7:
            pages["e1"] = sheet(b, rng, style_of(rng), "e1", "A-200", "ELEVATION", dims=False)
            both += 1
            refused += check(nl.levels(number(pages)), b) == 0    # (a crowded pair is not read, and the true steps beside it stand)
        else:
            check(nl.levels(number(pages)), b)
    assert refused >= 0.95 * both > 100, (refused, both)


def test_a_floor_left_out_is_never_stepped_over():
    rng, stated = random.Random(3), 0
    for i in range(200):
        b = building(rng)
        if len(b) < 4:
            continue
        k = rng.randrange(1, len(b) - 1)
        left = b[:k] + b[k + 1:]
        got = nl.levels(number({"s1": sheet(left, rng, style_of(rng), "s1", "A-300", "SECTION", dims=False), "e1": sheet(left, rng, style_of(rng), "e1", "A-200", "ELEVATION", dims=False)}))
        gone = {(b[k - 1][1], b[k + 1][1])}
        for iv in (got or {"derived": {"intervals": []}})["derived"]["intervals"]:
            pair = (iv["from_token"], iv["to_token"])
            last = b[k + 1][1] in ("ROOF", "BULKHEAD")            # the top floor's name gone: only the height can tell
            assert pair not in gone or (last and iv["inches"] <= nl.TALL_IN), (i, pair, b)
            stated += pair not in gone
    assert stated > 100


def test_an_existing_level_never_takes_the_new_ones_place():
    rng = random.Random(8)
    for how in ("one piece", "own line", "over it"):
        for i in range(40):
            b, style = building(rng), {"dec": 2, "br": ("<", ">"), "how": "plain", "lay": "one"}
            pages = {}
            for page, no, title in (("s1", "A-300", "SECTION"), ("e1", "A-200", "ELEVATION")):
                rows = sheet(b, rng, style, page, no, title, dims=False, noise=False)
                k = dict(page=page, sheet=no, title=title)
                name, _t, ft = b[0]
                old = f"{name.replace('PROPOSED ', '')} <{float(ft) + 0.66:.2f}'>"
                if how == "one piece":
                    rows.append(rec("EXIST " + old, 600, 800, **k))
                elif how == "own line":
                    rows += [rec("EXIST.", 600, 800, **k), rec(old, 635, 800, **k)]
                else:
                    rows += [rec("EXISTING", 600, 789, **k), rec(old, 600, 800, **k)]
                pages[page] = rows
            got = nl.levels(number(pages))
            assert check(got, b) == len(b) - 1, (how, b, got["derived"])
            assert got["derived"]["levels"][0]["elevation_ft"] == b[0][2]


def test_an_existing_buildings_section_is_no_section():
    rng, st = random.Random(1), {"dec": 2, "br": ("<", ">"), "how": "plain", "lay": "one"}
    b = building(rng)
    for title in ("EXISTING BUILDING SECTION", "DEMOLITION SECTION", "EXIST. ELEVATION"):
        assert nl.levels(number({"s1": sheet(b, rng, st, "s1", "A-300", title), "e1": sheet(b, rng, st, "e1", "A-301", title)})) is None


# ── one building, each rule by itself ───────────────────────────────────────

ST = {"dec": 2, "br": ("<", ">"), "how": "plain", "lay": "one"}
B = [("CELLAR", "CELLAR", Fraction("40.25")), ("1ST FLOOR", "FLOOR_1", Fraction("49.25")), ("2ND FLOOR", "FLOOR_2", Fraction("60.25")), ("ROOF", "ROOF", Fraction("71.25"))]


def two(b=B, other=B, **k):
    return {"s1": sheet(b, random.Random(1), ST, "s1", "A-300", "SECTION", dims=False, noise=False, **k),
            "e1": sheet(other, random.Random(2), ST, "e1", "A-200", "ELEVATION", dims=False, noise=False, **k)}


def said(pages):
    d = nl.levels(number(pages))["derived"]
    return [i["text"] for i in d["intervals"]], d["why"], [u["why"] for u in d["unread"]]


def test_the_plain_case():
    assert said(two()) == (["9'-0\"", "11'-0\"", "11'-0\""], None, [])


def test_another_sheet_at_another_height_withholds_every_figure():
    other = B[:2] + [("2ND FLOOR", "FLOOR_2", Fraction("61.25")), B[3]]
    steps, why, _ = said(two(other=other))
    assert steps == [] and "2ND FLOOR at 61.25'" in why and "60.25'" in why


def test_another_datum_is_no_disagreement_and_no_proof():
    other = [(n, t, ft - 40) for n, t, ft in B]
    steps, why, _ = said(two(other=other))
    assert steps == [] and "printed once" in why
    pages = two(other=other)
    pages["e2"] = [dict(r, page_id="e2", sheet_number="A-201") for r in two()["e1"]]
    assert said(pages)[0] == ["9'-0\"", "11'-0\"", "11'-0\""]


def test_a_riser_diagram_that_repeats_one_figure_is_neither_witness_nor_conflict():
    pages = two()
    pages["r"] = [rec(f"{n} EL (49.25')", 10, 20 * i, page="r", sheet="SP-1", title="RISER DIAGRAM") for i, (n, _t, _f) in enumerate(B)]
    assert said(pages)[0] == ["9'-0\"", "11'-0\"", "11'-0\""]
    alone = {"s1": pages["s1"], "r": pages["r"]}
    assert said(alone)[0] == []


def test_the_same_sheet_issued_twice_is_printed_once():
    pages = {"s1": two()["s1"], "s2": [dict(r, page_id="s2") for r in two()["s1"]]}
    assert "printed once" in said(pages)[1]


def test_a_row_stored_twice_or_with_no_place_is_printed_once():
    pages = {"s1": two()["s1"]}
    pages["s1"] += [dict(r, bbox=None, source="other reader") for r in pages["s1"]] + [dict(r, source="third reader") for r in pages["s1"]]
    assert "printed once" in said(pages)[1]


def test_a_dimension_between_two_drawings_of_a_sheet_proves_neither():
    """1ST FLOOR is read under the left elevation and 2ND FLOOR beside it under the right one; 11'-0" is a width between them."""
    k = dict(page="s1", sheet="A-200", title="ELEVATIONS")
    rows = [rec("1ST FLOOR <49.25'>", 200, 500, **k), rec("2ND FLOOR <60.25'>", 1800, 480, **k), rec("11'-0\"", 900, 490, **k)]
    assert said({"s1": rows})[0] == []


def test_a_storey_of_no_storeys_height_refuses_all():
    b = [B[0], ("1ST FLOOR", "FLOOR_1", Fraction("43.25")), *B[2:]]
    steps, why, _ = said(two(b, b))
    assert steps == [] and "no storey's height" in why


def test_a_tall_storey_needs_its_dimension():
    b = [B[0], B[1], ("2ND FLOOR", "FLOOR_2", Fraction("66.25")), ("ROOF", "ROOF", Fraction("77.25"))]
    steps, _w, short = said(two(b, b))
    assert steps == ["9'-0\"", "11'-0\""] and "17'-0\"" in short[0]
    pages = two(b, b)
    y = [r["bbox"][1] for r in pages["s1"] if r["quote"].startswith(("1ST", "2ND"))]
    dim = dict(page="s1", sheet="A-300", title="SECTION")
    pages["s1"].append(rec("17'-0\"", 1900, sum(y) / 2, **dim))   # printed across the sheet: a room's width
    assert said(pages)[0] == ["9'-0\"", "11'-0\""]
    pages["s1"].append(rec("17'-0\"", 1900, sum(y) / 2, up=True, **dim))
    assert said(pages)[0] == ["9'-0\"", "17'-0\"", "11'-0\""]


def test_a_floor_that_is_named_and_not_read_is_not_stepped_over():
    b = [("1ST FLOOR", "FLOOR_1", Fraction("49.25")), ("ROOF", "ROOF", Fraction("61.25"))]
    assert said(two(b, b))[0] == ["12'-0\""]
    pages = two(b, b)
    pages["e1"].append(rec("2ND FLOOR", 2000, 900, page="e1", sheet="A-200", title="ELEVATION"))
    steps, why, _ = said(pages)
    assert steps == [] and "between 1ST FLOOR and ROOF" in why


def test_a_level_in_unknown_words_between_two_floors_holds_that_step_only():
    pages = two()
    for p, no, t in (("s1", "A-300", "SECTION"), ("e1", "A-200", "ELEVATION")):
        pages[p].append(rec("RETAIL UPPER LEVEL <54.75'>", 2000, 420, page=p, sheet=no, title=t))
    steps, why, short = said(pages)
    assert steps == ["9'-0\"", "11'-0\""] and why is None and "RETAIL UPPER LEVEL" in short[0]


def test_an_elevation_between_two_names_belongs_to_neither():
    rows = [rec("1ST FLOOR", 100, 100), rec("<49.25'>", 152, 100), rec("2ND FLOOR", 200, 100)]
    assert nl.read_page(rows)["marks"] == {}


def test_a_tenth_of_a_foot_needs_the_dimension():
    st = dict(ST, dec=1)
    b = [("1ST FLOOR", "FLOOR_1", Fraction("49.2")), ("2ND FLOOR", "FLOOR_2", Fraction("60.2")), ("ROOF", "ROOF", Fraction("71.2"))]
    for dims, want in ((False, 0), (True, 2)):
        pages = {p: sheet(b, random.Random(4), st, p, no, t, dims=dims, noise=False) for p, no, t in (("s1", "A-300", "SECTION"), ("e1", "A-200", "ELEVATION"))}
        assert len(nl.levels(number(pages))["derived"]["intervals"]) == want


def test_a_set_with_no_section_says_nothing():
    assert nl.levels(number({"n": [rec(f"{n} <{float(f)}'>", 0, 20 * i, page="n", title="GENERAL NOTES") for i, (n, _t, f) in enumerate(B)]})) is None
    assert nl.levels({}) is None


# ── the product's own way ───────────────────────────────────────────────────

def evidence(pages):
    import server
    from tests.async_fake_mongo import AsyncFakeDB
    db = AsyncFakeDB()
    db["plan_records"].docs = [dict(r, _id=f"{p}{i}") for p, rows in number(pages).items() for i, r in enumerate(rows)]

    async def ids(_pid, **_k):
        return sorted(pages)
    with patch.object(server, "db", db), patch.object(server, "_current_record_page_ids", ids):
        got = asyncio.run(server._level_evidence("p", False))
        proof = asyncio.run(server._deck_levels_are_proof("p", got[0]["page_id"], {got[0]["page_id"]: "vector"})) if got else None
    return got, proof, [r for r in db["plan_records"].docs]


def test_the_3d_building_gets_its_floors():
    pages = {"s1": sheet(B, random.Random(1), ST, "s1", "A-300", "SECTION"), "e1": sheet(B, random.Random(2), dict(ST, lay="beside"), "e1", "A-200", "ELEVATION", dims=False)}
    got, proof, docs = evidence(pages)
    assert got and got[0]["payload"]["why"] is None and got[0]["payload"]["named_only"] is True
    lv = M3.resolve_levels(got[0])
    assert lv["ok"] and sorted(lv["levels"]) == ["CELLAR", "FLOOR_1", "FLOOR_2"], lv
    assert isinstance(proof, bool)
    mine, theirs = dh.derive_levels(docs), dh.levels_from_record(got[0])
    assert [i["text"] for i in mine["intervals"]] == [i["text"] for i in theirs["intervals"]] == ["9'-0\"", "11'-0\"", "11'-0\""]


def test_and_when_the_proof_is_short_it_says_so():
    got, _p, docs = evidence({"s1": two()["s1"]})
    lv = M3.resolve_levels(got[0])
    assert lv["ok"] is False and "could not be proven" in lv["reason"] and "printed once" in lv["reason"] and "no level marks" not in lv["reason"]
    assert dh.derive_levels(docs) is None


def test_a_set_that_prints_the_height_above_the_datum_is_read_as_it_was():
    rows = [rec(f"{n} {float(ft):.3f}' +{h}'-0\"", 0, 20 * i, title="SECTION") for i, (n, ft, h) in enumerate((("1ST FLOOR", 100, 0), ("2ND FLOOR", 110, 10), ("ROOF", 120, 20)))]
    got, _p, _d = evidence({"s1": rows, "e1": two()["e1"]})
    assert got[0]["payload"]["why"] is None and "named_only" not in got[0]["payload"]
