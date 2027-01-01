"""A set without one of its sheets: the other floors keep the holes they have with the whole set, and what rested on the missing sheet is said by name."""
import logging
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import test_a_drop_ends_at_its_fixture as E                                                                   # noqa: E402
import test_sleeve_duct_and_riser_holes as DH                                                                 # noqa: E402
import test_sleeve_shop_drawing_places as T                                                                   # noqa: E402
from lib import plan_sleeve_ducts as DU, plan_sleeve_places as P, plan_sleeve_store as SV                     # noqa: E402

FLOORS = "1234"
THE = {"1": "the 1st floor", "2": "the 2nd floor", "3": "the 3rd floor", "4": "the 4th floor"}
NUMBER = {"plumbing": "P-10", "mechanical": "M-10", "sprinkler": "SP-10", "structure": "S-10", "architect": "A-10"}


def whole():
    """Four floors with every trade. Each has pipes that go on, pipes that start or end, a drop, ducts with a note on both floors and on one only, a note whose place is not known, and risers
    of the sprinkler."""
    rows, sheets, scales = [], [], {f"A{f}": T.PPI for f in FLOORS}
    for f in FLOORS:
        way = "UP" if f == "1" else "DN" if f == "4" else "UP&DN"
        rows += [T.riser(f, "S-1", "sanitary", 100, 100, f'4" {way}'), T.riser(f, "V-2", "vent", 220, 140, f'2" {way}'), T.riser(f, "P-3", "cold water", 320 if f != "1" else 300, 60, f'1" CW {"DROP" if f == "3" else way}')]
        rows.append(T.riser(f, "W-5", "hot water", 420, 200, '1" DHW UP' if f in "13" else '1" DHW DN'))
        d = [DH.mark(300, 200, f"12X8 {way.replace('&', '/')}", 12, 8, tag="KE-1"), DH.mark(520, 60, "10X10 UP" if f in "13" else "10X10 DN", 10, 10, tag="TE-2"), *([DH.mark(560, 220, "14X6 UP", 14, 6)] if f in "13" else [])]
        lost = [DH.mark(480, 300, f"9X9 {'UP' if f in '13' else 'DN'}", 9, 9, tag="EF-7", why="its leader ends at no outline")]
        sheets.append(DH.sheet(f, d, lost=lost, boxes=[(620, 240, 20, 12)]))
        sheets.append(DH.sheet(f, [DH.mark(60, 300, f'4" STANDPIPE {way.replace("&", "/")}', d=4)], trade="sprinkler"))
    return {"plumbing": rows, "structure": [m for f in FLOORS for m in T.columns(f)], "scales": scales, "titles": {f"P-10{f}": f"{T.ORD[f]} FLOOR PLUMBING PLAN" for f in FLOORS}, "grids": {f"S{f}": T.GRID for f in FLOORS}, "rules": [], "page_sizes": {}, "proofs": {}, "shifts": [],
            "named": list(FLOORS), "trades": {"sheets": sheets}, "risers": [E.diagram(("P-3", "cold water", ["3", "2"], []), ("S-1", "sanitary", ["3", "2"], []), services=("cold water", "sanitary"))]}


def without(trade, f):
    """The same set when one sheet is not in it, as a reading of such a set would be."""
    h = whole()
    if trade == "plumbing":
        h["plumbing"] = [r for r in h["plumbing"] if r["plumbing_sheet"] != f"P-10{f}"]
    elif trade in ("mechanical", "sprinkler"):
        h["trades"]["sheets"] = [s for s in h["trades"]["sheets"] if (s["trade"], s["floors"]) != (trade, [f])]
    elif trade == "structure":
        h["structure"] = [m for m in h["structure"] if m["level"] != f"FLOOR_{f}"]
        h["grids"].pop(f"S{f}")
    elif trade == "riser diagram":
        h["risers"] = []
    else:
        why = f"no architect's plan of {THE[f]} was found"
        h["plumbing"] = [dict(r, a_sheet=None, registration=None, status="floor_not_placed", reason=why, at_arch=None) if r["plumbing_sheet"] == f"P-10{f}" else r for r in h["plumbing"]]
        h["structure"] = [m for m in h["structure"] if m["level"] != f"FLOOR_{f}"]
        h["grids"].pop(f"S{f}")
        h["scales"].pop(f"A{f}")
        for s in h["trades"]["sheets"]:
            s["regs"].pop(f"A{f}", None)
    return h


def read(h):
    return {d["floor"]["key"]: d for d in SV.floors(SV.unpack(SV.pack(h)), {})}


def holes(d):
    """{(trade, tag or size, place)}"""
    got = {("plumbing", s["tag"], tuple(round(v) for v in s["at_pt"])) for s in d["sleeves"]}
    return got | {("mechanical" if r["kind"] == "duct" else "sprinkler", r["size"]["text"], tuple(round(v) for v in r["at_pt"])) for r in d["ducts"]}


def words(d):
    """Everything a floor's drawing says beside its holes."""
    info = d["duct_info"] or {}
    return " | ".join([str(d["reason"]), *d["notes"], *d["not_read"], *(info.get("notes") or ()), str((d["checked"] or {}).get("text")), str(d["grids"].get("why")), *(n["reason"] for n in d["not_placed"]),
                       *(n["reason"] for n in info.get("not_placed") or ()), *(q["why"] or "" for q in d["questions"]), *(c for r in d["sleeves"] + d["ducts"] for c in r["confirm"])])


CASES = [(t, f) for t in ("plumbing", "mechanical", "sprinkler", "structure", "architect") for f in FLOORS] + [("riser diagram", "")]


@pytest.mark.parametrize("trade, f", CASES)
def test_the_other_floors_keep_their_holes_and_the_missing_sheet_is_named(trade, f):
    full, got = read(whole()), read(without(trade, f))
    assert set(got) >= set(full) and all(got[g]["no_plan"] and not holes(got[g]) for g in set(got) - set(full))        # (the top floor's plan is missing: the roof, that it would have told of, is named too)
    above = {"1": "2", "2": "3", "3": "4"}.get(f)
    for g in FLOORS:
        gone = {h for h in holes(full[g]) - holes(got[g])}
        new = {(r["size"]["text"], tuple(r["doubt"])) for r in got[g]["ducts"] if ("mechanical", r["size"]["text"], tuple(round(v) for v in r["at_pt"])) in holes(got[g]) - holes(full[g])}
        assert holes(got[g]) <= holes(full[g]) or g == f and trade == "mechanical" and all("no mechanical plan of this floor could be used" in " ".join(c) for _s, c in new), (g, new)       # the floor below sends it up, and no plan of this floor says otherwise
        if g == f:                                       # the floor itself: what the other trades show of it stays
            lost = {"plumbing": {"plumbing"}, "mechanical": {"mechanical"}, "sprinkler": {"sprinkler"}, "structure": set(), "architect": {"plumbing", "mechanical", "sprinkler"}}[trade]
        else:                                            # the floor over it: a hole that only the missing plan shows
            lost = set() if g != above or trade in ("structure", "riser diagram") else {"plumbing", "mechanical", "sprinkler"} if trade == "architect" else {trade}
        assert {t for t, _n, _at in gone} <= lost, (g, gone)
        if gone or g == f:
            said = words(got[g]).lower()
            assert (THE[f] in said or g == f and "this floor" in said) and {"structure": "framing", "architect": "architect"}.get(trade, trade) in said, (g, gone, said)


@pytest.mark.parametrize("f", FLOORS)
def test_the_ducts_of_a_floor_without_a_plumbing_plan_are_drawn_on_it_and_its_pipes_are_said_to_be_missing(f):
    full, d = read(whole())[f], read(without("plumbing", f))[f]
    ducts = {h for h in holes(full) if h[0] != "plumbing"}
    assert holes(d) == ducts and (ducts or f == "1") and not d["sleeves"]
    assert d["no_plan"] and "No plumbing plan of this floor was read" in " ".join(d["not_read"]) and THE[f] in d["reason"]
    assert SV.nothing_to_draw(d) is (not ducts) and [r["dims"] for r in d["ducts"]] == [r["dims"] for r in full["ducts"]]
    assert d["checked"]["framing"] and d["checked"]["text"] == full["checked"]["text"]
    from lib import plan_sleeve_dxf as X, plan_sleeve_sheet as H
    red = "PLUMBING: NOT IN THIS DRAWING"
    assert H.lacks(d)[0].startswith(red) and not H.lacks(full)
    if ducts:                                                # beside the title of the sheet, and in the CAD file
        import io
        import pypdfium2 as pdfium
        pdf = pdfium.PdfDocument(io.BytesIO(SV.drawn(d, {}, {"project": "x"})["pdf"]))
        assert red in " ".join(pdf[0].get_textpage().get_text_range().split()) and red.encode() in X.dxf(d)


def test_the_floors_over_and_under_a_missing_plumbing_plan_say_so():
    d = read(without("plumbing", "2"))
    assert any("No plumbing plan of the 2nd floor was read" in n for n in d["3"]["notes"]) and any("No plumbing plan of the 2nd floor" in n for n in d["1"]["notes"])
    assert not any("No plumbing plan of" in n for n in d["4"]["notes"])


@pytest.mark.parametrize("gone", ["3", "mezzanine", "roof"])
def test_a_mezzanine_keeps_its_place_when_the_plumbing_plan_beside_it_is_missing(gone):
    """It stands between the top floor and the roof, as the run of the framing plans shows; a run without the top floor's sheet does not show that it stands on the one before."""
    order = ["1", "2", "3", "mezzanine", "roof"]
    name = {"mezzanine": "MEZZANINE", "roof": "ROOF", **{f: f"{T.ORD[f]} FLOOR" for f in "123"}}
    h = {**whole(), "named": order, "scales": {f"A{f}": T.PPI for f in order}, "titles": {f"P-10{i}": f"{name[f]} PLUMBING PLAN" for i, f in enumerate(order)}, "grids": {}, "risers": []}
    say = lambda f: "UP" if f == "1" else "DN" if f == "roof" else "UP/DN"
    here = lambda r, i, f: dict(r, plumbing_sheet=f"P-10{i}", plumbing_page_id=f"P-10{i}", a_sheet=dict(r["a_sheet"], sheet_title=f"{name[f]} PLAN"))
    h["plumbing"] = [here(T.riser(f, "S-1", "sanitary", 100, 100, f'4" {say(f).replace("/", "&")}'), i, f) for i, f in enumerate(order) if f != gone]
    h["structure"] = [dict(m, level="MEZZANINE" if f == "mezzanine" else "ROOF" if f == "roof" else m["level"], s_sheet=dict(m["s_sheet"], page_id=f"S-10{i}", sheet_number=f"S-10{i}")) for i, f in enumerate(order) for m in T.columns(f)]
    h["trades"] = {"sheets": [DH.sheet(f, [DH.mark(300, 200, f"12X8 {say(f)}", 12, 8)]) for f in order]}
    got = read(h)
    assert list(got) == order and DU._set_of(SV.unpack(SV.pack(h))).mezz == 3.5
    for f in order[1:]:
        assert [r["basis"] for r in got[f]["ducts"]] == ["both_floors"], f


@pytest.mark.parametrize("trade", ["plumbing", "mechanical", "sprinkler", "compare"])
def test_what_fails_on_one_floor_is_a_named_row_there_and_nothing_else_is_lost(trade, monkeypatch, caplog):
    full = read(whole())
    if trade == "plumbing":
        was = P._through
        monkeypatch.setattr(P, "_through", lambda S, f, *a, **k: 1 / 0 if f == "3" else was(S, f, *a, **k))
    elif trade == "compare":
        from lib import plan_sleeve_compare as C
        monkeypatch.setattr(C, "compare", lambda d, *a, **k: 1 / 0 if d["floor"]["key"] == "3" else None)
    else:
        was = DU._cross
        monkeypatch.setattr(DU, "_cross", lambda doc, S, T_, f, t, *a, **k: (was(doc, S, T_, f, t, *a, **k), 1 / 0) if (f, t) == ("3", trade) else was(doc, S, T_, f, t, *a, **k))
    with caplog.at_level(logging.ERROR):
        got = {d["floor"]["key"]: d for d in SV.floors(SV.unpack(SV.pack(whole())), {}, holes=[{}] if trade == "compare" else None)}
    assert "ZeroDivisionError" in caplog.text
    for f in FLOORS:
        left = holes(full[f]) if f != "3" or trade == "compare" else {h for h in holes(full[f]) if h[0] != trade}
        assert holes(got[f]) == left, f
        failed = [w for w in got[f]["failed"]] if got[f].get("failed") else []
        assert bool(failed) == (f == "3")
    said = words(got["3"])
    assert "the app failed" in said and {"compare": "sleeve sheet"}.get(trade, trade) in said


@pytest.mark.parametrize("seed", range(40))
def test_whatever_is_missing_or_cannot_be_laid_the_reading_ends_and_nothing_fails(seed):
    """Several sheets missing, refused or without a scale at once: every floor has its document, and no step of it broke."""
    import random
    r, h = random.Random(seed), whole()
    for _n in range(r.randint(1, 5)):
        f, trade, how = r.choice(FLOORS), r.choice(list(NUMBER)), r.choice(["gone", "gone", "refused", "no scale"])
        if how == "no scale":
            h["scales"].pop(f"A{f}", None)
            continue
        sheet, refused = f"{NUMBER[trade]}{f}", {"usable": False, "refused": "registration not confident"}
        lay = (lambda x: dict(x, registration=refused, at_arch=None, status="not_placed", placement_refused="registration not confident")) if how == "refused" else lambda x: None
        h["plumbing"] = [x for x in ((lay(x) if x["plumbing_sheet"] == sheet else x) for x in h["plumbing"]) if x]
        h["trades"]["sheets"] = [s for s in h["trades"]["sheets"] if s["sheet"] != sheet or how == "refused"]
        for s in h["trades"]["sheets"]:
            if s["sheet"] == sheet:
                s["regs"] = {k: refused for k in s["regs"]}
        if trade == "structure":
            h["structure"] = [m for m in h["structure"] if m["level"] != f"FLOOR_{f}"]
        if trade == "architect":
            h["scales"].pop(f"A{f}", None)
            for s in h["trades"]["sheets"]:
                s["regs"].pop(f"A{f}", None)
    got = read(h)
    if any(x["plumbing_sheet"] for x in h["plumbing"]):
        assert set(FLOORS) <= set(got)
    for d in got.values():
        assert not d.get("failed"), d["failed"]
        n = d["ledger"]["marks"]
        assert n == sum(d["ledger"][k] for k in ("holes", "outlets", "asked", "named"))


def test_a_floor_whose_scale_is_not_known_is_compared_with_nothing():
    h = whole()
    h["scales"].pop("A2")
    full, got = read(whole()), read(h)
    assert holes(got["1"]) == holes(full["1"]) and holes(got["4"]) == holes(full["4"]) and not holes(got["2"]) and "scale" in words(got["2"])
