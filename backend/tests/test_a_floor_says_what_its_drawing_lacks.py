"""What a floor's sleeve drawing lacks is known in one place (lib.plan_sleeve_lacks) and said first, in every product: the floor list, the line over the plan, the sheet, the CAD file, the workbook
and the 3D. A complete set says nothing."""
import io
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import test_a_missing_sheet_takes_no_other_floor_down as M                                                    # noqa: E402
import test_sleeve_shop_drawing_places as T                                                                   # noqa: E402
from lib import plan_sleeve_ducts as DU, plan_sleeve_places as P, plan_sleeve_store as SV                     # noqa: E402

FLOORS = "1234"
PLAN = {"plumbing": "plumbing plan", "mechanical": "mechanical plan", "sprinkler": "sprinkler plan"}


def listed(docs):
    """The floor list as the screen gets it: {floor: the first words}, and what is said once for the set."""
    p = SV.list_payload(list(docs.values()), None, sets=[], track="filed", made_at=None, date="")
    return {f["key"]: f["lacks"] for f in p["floors"]}, p["lacks"]


def above(d):
    return [x["text"] for x in SV.floor_payload(d, None)["lacks"]]


def two_kinds(titles=("DOMESTIC WATER PLAN", "SANITARY AND VENT PLAN"), gone=(), floors=FLOORS):
    """A set that draws its water on one plan of each floor and its drains on another."""
    h = M.whole()
    h["titles"] = {}
    rows = []
    for r in h["plumbing"]:
        f = r["plumbing_sheet"][-1]
        k = 0 if r["tag_system"] in ("cold water", "hot water") else 1
        no = f"P-{k + 1}0{f}"
        if (k, f) not in gone:
            rows.append(dict(r, plumbing_sheet=no, plumbing_page_id=no))
            h["titles"][no] = f"{T.ORD[f]} FLOOR {titles[k]}"
    return dict(h, plumbing=rows)


def test_a_whole_set_says_nothing():
    for h in (M.whole(), two_kinds(), two_kinds(("PLUMBING PLAN", "PLUMBING PLAN"))):
        docs = M.read(h)
        first, _all = listed(docs)
        assert set(first.values()) == {None} and not any(above(d) for d in docs.values())


@pytest.mark.parametrize("trade", list(PLAN))
@pytest.mark.parametrize("f", FLOORS)
def test_the_floor_without_one_of_its_plans_says_so_in_its_first_words(trade, f):
    docs = M.read(M.without(trade, f))
    first, _all = listed(docs)
    some = any(t == trade for t, _size, _at in M.holes(docs[f]))                 # a hole that the floor below shows is drawn: then the trade is not complete, and not missing
    assert first[f].startswith("Not complete: " if some else "Missing: ") and f"no {PLAN[trade]} was found" in first[f]
    assert any(("NOT COMPLETE" if some else "NOT IN THIS DRAWING") in t and PLAN[trade] in t for t in above(docs[f])) and (not some or "is drawn" in above(docs[f])[0])
    for g in FLOORS:
        if g == f:
            continue
        over = trade == "plumbing" and int(g) == int(f) + 1                     # the floor over it: a pipe that comes up is known from the missing plan only
        assert bool(first[g]) == over and bool(above(docs[g])) == over, (g, first[g])
        if over:
            assert first[g] == f"Not complete: no plumbing plan of {M.THE[f]}, the floor below, was used."
            assert "coming up through this slab is not in this drawing" in above(docs[g])[0]


@pytest.mark.parametrize("titles", [("DOMESTIC WATER PLAN", "SANITARY AND VENT PLAN"), ("WATER & GAS PLAN", "WASTE AND VENT PLAN"), ("PLUMBING PLAN", "PLUMBING PLAN")])
@pytest.mark.parametrize("kind, f", [(0, "2"), (1, "2"), (1, "3"), (1, "4")])
def test_a_floor_that_lost_one_of_its_two_plumbing_plans_names_the_pipes(titles, kind, f):
    full, docs = M.read(two_kinds(titles)), M.read(two_kinds(titles, {(kind, f)}))
    first, _all = listed(docs)
    assert len(docs[f]["sleeves"]) < len(full[f]["sleeves"])
    want, other = (("water", "sanitary"), ("sanitary", "water"))[kind]
    missing = first[f].split(".")[0].split(" (")[0]
    assert missing.startswith("Missing: ") and want in missing and other not in missing and "plan was found" in first[f]
    assert any(want.upper() in t and "NOT IN THIS DRAWING" in t for t in above(docs[f]))
    assert all(first[g] is None or first[g].startswith("Not complete") and int(g) == int(f) + 1 for g in FLOORS if g != f), first


def test_a_plan_that_draws_the_pipes_has_them_whatever_its_title_says():
    """One sheet's title leaves the vents out that it draws: nothing is missing, on that floor and on the one over it."""
    h = two_kinds()
    for i, f in enumerate(FLOORS):
        say = {"1": "UP", "4": "DN"}.get(f, "UP&DN")
        h["plumbing"] += [dict(T.riser(f, f"V-{n}", "vent", 540 + 20 * n, 120, f'2" {say}'), plumbing_sheet=f"P-20{f}", plumbing_page_id=f"P-20{f}") for n in (7, 8, 9)]
    h["titles"]["P-201"] = "1ST FLOOR SANITARY PLAN"
    first, _all = listed(M.read(h))
    assert set(first.values()) == {None}
    h["plumbing"] = [r for r in h["plumbing"] if (r["plumbing_sheet"], r["tag_system"]) != ("P-201", "vent")]      # and when it draws none of them, they are missing
    assert "vent" in listed(M.read(h))[0]["1"]


def test_what_another_plan_always_draws_of_a_service_does_not_stand_for_its_own_plan():
    """Every floor's water plan draws two gas pipes, and a gas plan draws three more: without the gas plan of the third floor its pipes are missing there."""
    def rows(f, no, n0, n):
        say = {"1": "UP", "4": "DN"}.get(f, "UP&DN")
        return [dict(T.riser(f, f"G-{i}", "gas", 60 + 45 * i, 320, f'1" {say}'), plumbing_sheet=no, plumbing_page_id=no) for i in range(n0, n0 + n)]
    h = two_kinds(("WATER PLAN", "SANITARY AND VENT PLAN"))
    for f in FLOORS:
        h["plumbing"] += rows(f, f"P-10{f}", 1, 2) + rows(f, f"P-30{f}", 3, 3)
        h["titles"][f"P-30{f}"] = f"{T.ORD[f]} FLOOR GAS PLAN"
    assert set(listed(M.read(h))[0].values()) == {None}
    first, _all = listed(M.read(dict(h, plumbing=[r for r in h["plumbing"] if r["plumbing_sheet"] != "P-303"])))
    assert "gas pipes (no gas plan was found)" in (first["3"] or "") and "no gas plan of the 3rd floor, the floor below, was used" in (first["4"] or "")


def test_one_pipe_is_enough_where_the_plan_does_the_same_work_under_another_title():
    """All drains of a floor stand on one plan; on one floor its title leaves the vents out, and it draws one."""
    h = two_kinds(("DOMESTIC WATER PLAN", "SANITARY AND VENT PLAN"))
    for f in FLOORS:
        say = {"1": "UP", "4": "DN"}.get(f, "UP&DN")
        h["plumbing"] += [dict(T.riser(f, f"V-{n}", "vent", 540 + 20 * n, 120, f'2" {say}'), plumbing_sheet=f"P-20{f}", plumbing_page_id=f"P-20{f}") for n in ((7,) if f == "2" else (7, 8, 9))]
    h["plumbing"] = [r for r in h["plumbing"] if not (r["plumbing_sheet"] == "P-202" and r["tag_system"] == "vent" and r["tag_id"] != "V-7")]
    h["titles"]["P-202"] = "2ND FLOOR SANITARY PLAN"
    assert sum(r["plumbing_sheet"] == "P-202" and r["tag_system"] == "vent" for r in h["plumbing"]) == 1
    assert "vent" not in (listed(M.read(h))[0]["2"] or "")


@pytest.mark.parametrize("titles", [("PLUMBING PLAN", "DRAINAGE PLAN"), ("WATER PLAN", "PLUMBING PLAN"), ("PLUMBING PLAN - EAST", "PLUMBING PLAN - WEST")])
@pytest.mark.parametrize("f", ["2", "3"])
def test_a_service_that_runs_below_and_above_a_floor_is_asked_about_there_whatever_the_titles_say(titles, f):
    whole = two_kinds(titles)
    assert set(listed(M.read(whole))[0].values()) == {None}
    docs = M.read(dict(whole, plumbing=[r for r in whole["plumbing"] if r["plumbing_sheet"] != f"P-20{f}"]))
    first, _all = listed(docs)
    assert "sanitary" in (first[f] or "") and any("sanitary" in t.lower() for t in above(docs[f]))
    from lib import plan_sleeve_lacks as LA
    assert any("anitary" in x["what"] for x in LA.for_the_3d(docs[f]))


def test_the_question_about_a_service_with_no_pipe_reads_as_one():
    h = M.whole()
    h["plumbing"] = [r for r in h["plumbing"] if (r["plumbing_sheet"][-1], r["tag_system"]) != ("3", "sanitary")]
    docs = M.read(h)
    first, _all = listed(docs)
    assert first["3"] == "To check: no sanitary pipe was read on the plans of this floor." and first["4"] is None
    assert above(docs["3"])[0].startswith("CHECK: No sanitary pipe was read on the plans of this floor, and floors below and above it have them.") and not any(x["sure"] for x in docs["3"]["lacks"])


def test_a_plan_whose_number_could_not_be_read_is_not_called_none():
    from lib import plan_sleeve_lacks as LA
    docs = M.read(dict(M.whole(), scales={k: v for k, v in M.whole()["scales"].items() if k != "A2"}))
    raw = [dict(d, plumbing_plans=[dict(p, sheet=None) for p in d["plumbing_plans"]]) for d in docs.values()]
    d = next(d for d in LA.mark(raw) if d["floor"]["key"] == "2")
    said = " ".join([LA.first_words(d), *[x["text"] for x in LA.lines(d)], *[x["why"] for x in LA.for_the_3d(d)]])
    assert "None" not in said and "its plumbing plan could not be used" in said


def test_one_more_sheet_of_a_floor_makes_no_second_kind():
    """A plan drawn larger for one floor is no kind of plan that the others lack."""
    h = M.whole()
    h["plumbing"].append(dict(T.riser("2", "S-9", "sanitary", 500, 300, '4" UP&DN'), plumbing_sheet="P-402", plumbing_page_id="P-402"))
    h["titles"]["P-402"] = "2ND FLOOR PLUMBING PLAN"
    assert set(listed(M.read(h))[0].values()) == {None}


def test_a_roof_without_a_plan_is_asked_and_not_called_wrong():
    h = M.whole()
    h["named"] = [*FLOORS, "roof"]
    docs = M.read(h)
    first, _all = listed(docs)
    assert first["roof"] == "To check: no plumbing, mechanical or sprinkler plan was found for this floor." and first["4"] is None
    assert any(t.startswith("CHECK: No plumbing plan was found for the roof. Do pipes go through it?") for t in above(docs["roof"])) and not any(x["sure"] for x in docs["roof"]["lacks"])


@pytest.mark.parametrize("gone, first_word", [("mezzanine", "Missing: plumbing (no plumbing plan was found)."), ("roof", "To check: no plumbing plan was found for this floor.")])
def test_a_floor_between_two_that_have_it_is_missing_it_and_the_last_one_is_asked(gone, first_word):
    """The framing plans show where the mezzanine stands."""
    order, name = ["1", "2", "3", "mezzanine", "roof"], {"mezzanine": "MEZZANINE", "roof": "ROOF", **{f: f"{T.ORD[f]} FLOOR" for f in "123"}}
    say = {"1": "UP", "roof": "DN"}
    rows = [T.riser(f, "S-1", "sanitary", 100, 100, f'4" {say.get(f, "UP&DN")}') for f in order]
    h = {**M.whole(), "named": order, "scales": {f"A{f}": T.PPI for f in order}, "titles": {f"P-10{i}": f"{name[f]} PLUMBING PLAN" for i, f in enumerate(order)}, "grids": {}, "risers": [], "trades": {"sheets": []}}
    h["structure"] = [dict(m, level={"mezzanine": "MEZZANINE", "roof": "ROOF"}.get(f, m["level"]), s_sheet=dict(m["s_sheet"], page_id=f"S-10{i}", sheet_number=f"S-10{i}")) for i, f in enumerate(order) for m in T.columns(f)]
    h["plumbing"] = [dict(r, plumbing_sheet=f"P-10{i}", plumbing_page_id=f"P-10{i}", a_sheet=dict(r["a_sheet"], sheet_title=f"{name[f]} PLAN")) for i, (f, r) in enumerate(zip(order, rows)) if f != gone]
    docs = M.read(h)
    first, _all = listed(docs)
    assert first[gone] == first_word and first["2"] is None and first["3"] is None


def test_what_no_floor_has_is_said_once_for_the_set():
    h = M.whole()
    h["trades"]["sheets"] = [s for s in h["trades"]["sheets"] if s["trade"] != "sprinkler"]
    first, for_all = listed(M.read(h))
    assert set(first.values()) == {None} and sum("sprinkler" in t for t in for_all) == 1 and sum("gas" in t for t in for_all) == 1


def test_a_plan_that_is_there_and_could_not_be_used_says_why():
    h = M.whole()
    h["scales"].pop("A2")
    docs = M.read(h)
    first, _all = listed(docs)
    assert first["2"].startswith("Missing: plumbing (P-102 could not be used)") and "scale" in above(docs["2"])[0] and "was found" not in first["2"]
    bad = {"usable": False, "refused": "registration not usable: two peaks tie: 9 anchors at (1, 2)"}
    h = M.whole()
    h["plumbing"] = [dict(r, registration=bad, at_arch=None, status="not_placed", placement_refused=bad["refused"]) if r["plumbing_sheet"] == "P-103" else r for r in h["plumbing"]]
    d = M.read(h)["3"]
    assert "P-103 could not be used" in listed({"3": d})[0]["3"] and "registration" not in " ".join(above(d)) and "peaks" not in " ".join(above(d))


def test_every_lack_of_a_floor_is_said_and_not_only_the_first(monkeypatch):
    was = DU._cross
    monkeypatch.setattr(DU, "_cross", lambda doc, S, T_, f, t, *a, **k: 1 / 0 if (f, t) == ("2", "mechanical") else was(doc, S, T_, f, t, *a, **k))
    h = M.without("plumbing", "2")
    h["trades"]["sheets"] = [s for s in h["trades"]["sheets"] if (s["trade"], s["floors"]) != ("sprinkler", ["2"])]
    docs = M.read(h)
    first, _all = listed(docs)
    assert all(t in first["2"] for t in ("plumbing (no plumbing plan was found)", "ducts (the app failed on it)", "sprinkler and standpipe risers (no sprinkler plan was found)"))
    assert [x["trade"] for x in docs["2"]["lacks"]][:3] == ["plumbing", "mechanical", "sprinkler"]


def test_a_floor_whose_pipes_failed_is_not_said_to_have_no_plan(monkeypatch):
    was = P._through
    monkeypatch.setattr(P, "_through", lambda S, f, *a, **k: 1 / 0 if f == "3" else was(S, f, *a, **k))
    first, _all = listed(M.read(M.whole()))
    assert first["3"] == "Missing: plumbing (the app failed on it)."


def test_every_product_says_the_same():
    import pypdfium2 as pdfium
    from lib import plan_model3d_systems as L, plan_sleeve_dxf as X, plan_sleeve_xlsx as W
    docs = M.read(two_kinds(gone={(1, "3")}))
    d = docs["3"]
    red = [x["text"] for x in d["lacks"] if x["sure"]]
    assert len(red) == 1 and "SANITARY AND VENT PIPES: NOT IN THIS DRAWING" in red[0]
    pdf = pdfium.PdfDocument(io.BytesIO(SV.drawn(d, {}, {"project": "x"})["pdf"]))
    assert red[0] in " ".join(pdf[0].get_textpage().get_text_range().split())
    assert red[0][:60].encode() in X.dxf(d)
    wb = W.workbook(list(docs.values()))
    assert wb.sheetnames[0] == "Not in this drawing" and ("3rd floor", "missing", red[0]) in [tuple(r) for r in wb["Not in this drawing"].values]
    row = next(f for f in L.risers_of(list(docs.values())) if f["floor"] == "3")
    assert row["lacks"] == [{"what": "Sanitary and vent pipes", "why": "no sanitary and vent plan of this floor was found in this set"}]
    from lib.plan_model3d_plain import known
    said = L.pipe_gaps(L.risers_of(list(docs.values())), ["FLOOR_1", "FLOOR_2", "FLOOR_3", "FLOOR_4"], lambda fs: " on " + ", ".join(fs))
    assert [(x["what"], x["levels"]) for x in said] == [("Sanitary and vent pipes on FLOOR_3", ["FLOOR_3"])] and known(said[0]["why"]) == said[0]["why"]


def test_a_book_of_a_whole_set_has_no_such_sheet():
    from lib import plan_sleeve_xlsx as W
    h = M.whole()
    h["plumbing"].append(dict(T.riser("2", "G-1", "gas", 540, 300, '1" GAS UP&DN')))
    h["plumbing"].append(dict(T.riser("2", "L-1", "storm", 560, 320, '4" ST UP&DN')))
    docs = M.read(h)
    assert not listed(docs)[1] and "Not in this drawing" not in W.workbook(list(docs.values())).sheetnames

