"""ONE ANSWER FOR A PIPE MARKED DROP: the sleeve drawing, the takeoff, the clash list and the 3D say the same of it, whatever the drawings show and whatever a person
answered, and an answer that is changed or taken back changes all four (lib.plan_drops_told). Made-up drawings only."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_a_drop_ends_at_its_fixture as D  # noqa: E402
import test_a_drop_is_always_on_the_sheet as A  # noqa: E402
import test_sleeve_shop_drawing_places as T  # noqa: E402
from lib import plan_drops as DR  # noqa: E402
from lib import plan_drops_told as TD  # noqa: E402
from lib import plan_model3d_systems as M  # noqa: E402
from lib import plan_sleeve_drop_sheet as DP  # noqa: E402
from lib import plan_takeoff_pipes as TP  # noqa: E402

XY = (100 * T.PPI, 100 * T.PPI)
SHEET = {"page_id": "A2", "sheet_number": "A-102.00"}


def place(slots=1, sv="cold water", in_concrete=False):
    """A stored place of the clash list without a hole for this pipe, with other pipes beside it."""
    kinds = [sv, "sanitary", "vent"][:slots]
    return {"record_type": "clash_inconsistency", "difference": "no_sleeve", "track": "filed", "floor": "2", "a_sheet": SHEET, "listed": True, "in_concrete": in_concrete, "systems": sorted(kinds), "pipes": slots,
            "slots": [{"kind": k, "kinds": [k], "state": "none", "nearest_in": None, "near_holes": 0} for k in kinds], "entries": [{"x": XY[0] + 40.0 * i, "y": XY[1]} for i in range(slots)],
            "riser": {"plumbing_sheet": "P-102"}}


def told_of(docs):
    return TD.Told([{k: v for k, v in f.items() if k in ("page_id", "floor", "drops")} for f in M.risers_of(list(docs.values()))])


def said(docs, rows, row, sheets, sv="cold water", tag="P-1", more=None):
    """{product: "no hole" | "to confirm" | "goes through"} of the pipe `tag` of the 2nd floor."""
    d, told = docs["2"], told_of(docs)
    ring = [r for r in DP.rows_of(d) if r["tag"] == tag]
    hole = [s for s in d["sleeves"] if s["tag"] == tag]
    assert len(ring) + len(hole) == 1
    word = lambda no_hole, unsure: "no hole" if no_hole else "to confirm" if unsure else "goes through"                         # noqa: E731
    out = {"sheet": word(ring, hole and hole[0].get("whole"))}
    stood = told.row(D.stored(row, arch_page_id="A2"), "FLOOR_2")
    out["3d"] = word(M.goes_down(stood).get(sv) is False, stood.get("drop_open"))
    held = {"risers": sheets, "scales": D.SCALES, "titles": {}, "others": more or {}}
    if sheets is not None:
        at = next(r for r in TP.read(held, rows, told)["risers"] if r.tag == tag and r.service == sv)
        ways = at.plan["2"].get("drops") or ""
        assert ("2" in at.crossed) == (not ways or ways.endswith("to confirm")), (at.crossed, ways)
        out["takeoff"] = word(ways and not ways.endswith("to confirm"), ways)
    got = TD.clash_rows([place(sv=sv)], {"filed": told})
    out["clash"] = word(not got, got and got[0].get("drops_open"))
    return out


@pytest.mark.parametrize("dia", DR.DIAGRAM)
def test_the_four_say_the_same_whatever_the_drawings_show(dia):
    n = 0
    for note in DR.NOTE:
        for spot in ("alone", "twice"):
            for low in DR.BELOW:
                printed, under = D.NOTES[note][0][0]("CW"), D.FLOORS_BELOW[low][0][0]("cold water")
                under, more = under if isinstance(under, tuple) else (under, {})
                row = dict(T.riser("2", "P-1", "cold water", 100, 100, None), note_strokes={"right": printed["right"]} if "right" in printed else None, note_ocr={"right": printed["ocr"]} if "ocr" in printed else {})
                rows = [*under, row] if spot == "alone" else [*under, row, *D.PLACES["twice"][0][0]("cold water")]
                sheets = D.DIAGRAMS[dia][0][0]("cold water")
                docs = T.build(rows, riser_sheets=sheets, **more)
                sure = D.belongs("cold water", note, spot, dia, low) == ("hole", None)               # a sheet shows it going on: a hole like any other
                if spot == "twice":                                  # the tag stands twice on the floor: the one at this place is meant
                    v, = [v for v in told_of(docs).by[("A2", "2")] if abs(v["at"][0] - XY[0]) < 1] or [None]
                    assert sure if v is None else v["hole"], (note, low)
                    continue
                if note == "picture":
                    v, = told_of(docs).by[("A2", "2")] or [None]
                    assert sure if v is None else v["hole"], (note, low)
                    continue
                got = said(docs, rows, row, sheets)
                n += 1
                assert len(set(got.values())) == 1, (note, low, got)
                assert (got["sheet"] == "no hole") == (D.belongs("cold water", note, spot, dia, low)[0] != "hole"), (note, low, got)
    assert n >= 2 * len(DR.BELOW)


def test_the_answer_reaches_all_four_and_so_does_its_change_and_its_withdrawal():
    row = A.drop("2", "P-1", 100)
    of = lambda docs: said(docs, A.ROWS, row, A.LOST)                                             # noqa: E731
    docs = A.build()
    assert set(of(docs).values()) == {"to confirm"}
    yes = A.answer(docs, "yes")
    assert set(of(A.build(yes)).values()) == {"no hole"}
    first = A.asked(docs)["2"]["choices"][0]["id"]
    no = A.answer(docs, [first], yes)
    got = of(A.build(no))
    assert set(got.values()) == {"goes through"}, got
    assert set(of(A.build(A.answer(docs, "not_sure", no))).values()) == {"to confirm"} and set(of(A.build({"answers": []})).values()) == {"to confirm"}
    for p in (yes, no):
        for a in p["answers"]:
            a["set"] = "filed"
    marks = [TD.mark(p, "filed") for p in ({"answers": []}, yes, no)]
    assert marks[0] is None and len(set(marks)) == 3 and TD.mark(yes, "post_co") != marks[1]
    assert M.placed_mark(yes, "filed") != M.placed_mark(no, "filed") and M.placed_mark({}, "filed") is None


def test_a_drop_that_is_only_called_one_is_stamped_and_the_stored_clash_list_can_take_it_back():
    row = D.stored(A.drop("2", "P-1", 100))
    r, = DR.stamp([row], [], D.SCALES)
    assert r["drop"]["state"] == "called" and TD.proven(r) is None and M.goes_down(r) == {"cold water": False}
    assert TD.proven(dict(r, drop=dict(r["drop"], state="ends"))) and TD.proven(None) is None
    assert TD.clash_rows([place()], {}) == [place()]                                              # nothing is known of the sleeve drawing: the list is as it was stored


def ring(state="person", **k):
    return {"at": XY, "r": T.PPI, "service": "cold water", "tag": "P-1", "hole": False, "sure": state != "called", "state": state, "line": "CW DROP", "sheet": "P-102.00", "by": "Pat" if state == "person" else None, "why": "w", **k}


def of_one(v):
    return {"filed": TD.Told([{"page_id": "A2", "floor": "2", "drops": [v]}])}


def test_a_place_of_more_pipes_loses_the_one_that_ends_and_its_counts_follow():
    from lib import plan_clash_concrete as X
    counts = {k: 0 for k in X.COUNTED_AS.values()} | {"risers": 9, "none_within_30": 3, "matched": 6}
    total = {"record_type": "clash_inconsistency", "difference": "summary", "track": "filed", "floor": "2", "a_sheet": SHEET, "counts": counts, "message": "x"}
    got, summ = TD.clash_rows([place(3), total], of_one(ring()))
    assert got["pipes"] == 2 and [s["kind"] for s in got["slots"]] == ["sanitary", "vent"] and got["systems"] == ["sanitary", "vent"] and got["listed"] and len(got["entries"]) == 2
    assert got["message"].startswith("no hole for 2 of 2 drawn pipes") and (summ["counts"]["risers"], summ["counts"]["none_within_30"], summ["counts"]["matched"]) == (8, 2, 6) and "8 drawn pipes" in summ["message"]
    other = [dict(place(), track="post_co"), dict(place(), floor="3"), dict(place(), a_sheet={"page_id": "A9"})]
    assert TD.clash_rows(other, of_one(ring())) == other                                          # another set, another floor, another plan
    kept, = TD.clash_rows([place()], of_one(ring(hole=True, sure=False, state="open")))
    assert kept["drops_open"] == ["CW DROP on P-102"] and kept["slots"] == place()["slots"]


@pytest.mark.parametrize("state, words", [("ends", "it is shown to end at its fixture"), ("called", "taken to end, to be checked"), ("person", "Pat said that it ends"), ("through", "Pat said that it goes on through")])
def test_at_a_beam_the_words_are_those_of_today(state, words):
    from lib import plan_clash_beam_floor as B
    passes = {"state": "open", "why": B.drop_words("CW DROP", "open"), "line": "CW DROP"}
    e = B.class_of({"what": "riser", "x": XY[0], "y": XY[1], "plumbing_sheet": "P-102.00", "residual_in": 1.0, "measured": {"within_tolerance": True, "tolerance_basis": "drawn at the face"}}, passes)
    assert e["site_why"] == passes["why"] and e["tolerance_basis"] + "." == e["site_why"]
    row = {"record_type": "clash_within_tolerance", "track": "filed", "floor": "2", "a_sheet": SHEET, "source": "riser", "frame": {"tag": "B-1", "polygon_a": [[0, 0], [9, 0], [9, 9]]}, "entries": [e]}
    r, = TD.clash_rows([row], of_one(ring(state, hole=state == "through", by="Pat")))
    got = r["entries"][0]
    if state == "through":                                # what was held back because nobody knew it is not held back any more: the place is what it measures
        assert words in got["goes_on"] and "site_why" not in got and got["tolerance_basis"] == "drawn at the face"
    else:
        assert words in got["site_why"] and got["tolerance_basis"] + "." == got["site_why"]
    assert bool(got.get("called_drop")) == (state != "through") and "called_drop" not in e


# ── through the server ─────────────────────────────────────────────────────

def test_over_http_an_answer_reaches_the_other_three_and_until_then_the_list_says_so(monkeypatch):
    """The answer is given on the sleeve screen; the 3D's part of the sleeve drawing is made again behind it; the takeoff and the clash list go by that. Before it is made, the pipe goes through and the list says that
    it is being brought up to date. The same when the answer is taken back."""
    import asyncio
    from unittest.mock import patch

    import test_sleeve_drawing_routes as W
    from lib import plan_clash as C
    from lib import plan_clash_concrete as X
    from lib import plan_sleeve_store as SV
    server, pid = W.server, str(W.PROJ)
    rows = [*D.LOW, D.WATER, A.drop("2", "P-1", 100)]
    inp = {"plumbing": rows, "structure": [m for f in "123" for m in T.columns(f)], "scales": D.SCALES, "titles": {}, "grids": {f"S{f}": T.GRID for f in "123"}, "shifts": [], "rules": [], "proofs": {},
           "page_sizes": {}, "risers": A.LOST}
    db = W.db_with(dict(W.held(), data=SV.pack(inp)))
    pipe = {"footprint_arch": {"x": XY[0], "y": XY[1], "r": 3.0}, "systems": ["cold water"], "tag_id": "P-1", "plumbing_sheet": "P-102", "row": {}}
    hole = {"kind": "round", "footprint_arch": {"x": XY[0] + 900.0, "y": XY[1], "r": 3.0}, "systems": ["dcw"], "system": "dcw", "sheet": "SL-1"}
    got = X.riser_sleeve_differences([pipe], [hole], "2", [], SHEET, "filed", T.PPI)
    db[C.COLLECTION].docs += [dict(r, _id=f"c{i}", project_id=pid) for i, r in enumerate([{"record_type": "clash_summary", "emit_version": C.EMIT_VERSION, "track": "filed", "flags": 0, "within_tolerance": 0}, got["summary"], *got["groups"]])]
    soon = []
    monkeypatch.setattr(server, "_model3d_soon", soon.append)
    server._CLASH_LISTS.clear()

    async def seen():
        with patch.object(server, "db", db):
            return (await server._clash_stored(pid))["payload"], (await server._riser_inputs(pid))["filed"], await server._model3d_risers(pid), await server._takeoff_summary_fingerprint(pid)

    async def made():
        with patch.object(server, "db", db):
            return await server._model3d_make_risers(pid)

    def state():
        payload, pipes, (hold, _why), mark = asyncio.run(seen())
        at = next(r for r in pipes["risers"] if r.tag == "P-1").plan["2"].get("drops")
        return len(payload["items"]), at, payload.get("being_updated"), [v["state"] for r in hold for f in r["floors"] for v in f.get("drops") or ()], mark
    asyncio.run(made())
    first = state()
    assert first[:4] == (1, "called a drop on the plan, to confirm", None, ["open"])
    q = next(q for q in W.ask(db, "admin", ("GET", "/2", None))[0].json()["questions"] if q["kind"] == "drops")
    assert W.ask(db, "admin", ("PUT", "/2/answer", {"id": q["id"], "value": "yes", "looked": [c["id"] for c in q["choices"]]}))[0].status_code == 200 and soon == [pid]
    wait = state()
    assert wait[:4] == (1, "called a drop on the plan, to confirm", TD.COMING, []) and wait[4] != first[4]              # nothing of an earlier answer is shown meanwhile
    asyncio.run(made())
    yes = state()
    assert yes[:4] == (0, "ends at the fixture", None, ["person"]) and yes[4] not in (first[4], wait[4])
    back = W.ask(db, "admin", ("PUT", "/2/answer", {"id": q["id"], "value": "not_sure"}))
    assert back[0].status_code == 200 and len(soon) >= 2
    assert state()[:3] == (1, "called a drop on the plan, to confirm", TD.COMING)
    asyncio.run(made())
    assert state()[:4] == first[:4]


def test_over_http_a_yes_without_every_picture_is_refused():
    import test_sleeve_drawing_routes as W
    from lib import plan_sleeve_store as SV
    rows = [*D.LOW, D.WATER, A.drop("2", "P-1", 100)]
    inp = {"plumbing": rows, "structure": [m for f in "123" for m in T.columns(f)], "scales": D.SCALES, "titles": {}, "grids": {f"S{f}": T.GRID for f in "123"}, "shifts": [], "rules": [], "proofs": {},
           "page_sizes": {}, "risers": A.LOST}
    db = W.db_with(dict(W.held(), data=SV.pack(inp)))
    q = next(q for q in W.ask(db, "admin", ("GET", "/2", None))[0].json()["questions"] if q["kind"] == "drops")
    no, = W.ask(db, "admin", ("PUT", "/2/answer", {"id": q["id"], "value": "yes", "shown": q["shown"]}))
    assert no.status_code == 422 and no.json()["detail"].startswith("0 of 1 looked at")


def test_a_job_read_by_an_older_app_is_told_to_read_its_drawings_again():
    import test_sleeve_drawing_routes as W
    from lib import plan_sleeve_store as SV
    for version, words in ((None, "The app reads more pipe sizes now. Read the drawings again to get them."), (SV.VERSION, None)):
        db = W.db_with(dict(W.held(), **({"version": version} if version else {})))
        assert W.ask(db, "admin", ("GET", "", None))[0].json()["read_again"] == words
