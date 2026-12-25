"""One order of floors and one way to say them, whatever way the titles print a floor; and which plan of a floor is used."""
import copy
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import plan_clash as C  # noqa: E402
from lib import plan_clash_run as R  # noqa: E402
from lib import plan_sheet_kind as K  # noqa: E402

FORMS = ["LEVEL {n} PLAN", "LEVEL {n} FLOOR PLAN", "LEVEL {w} PLAN", "{W} LEVEL PLAN", "{o} LEVEL PLAN", "{o} LEVEL FRAMING PLAN", "LEVEL 0{n} PLAN"]
WORDS = {2: ("TWO", "SECOND", "2ND"), 3: ("THREE", "THIRD", "3RD"), 5: ("FIVE", "FIFTH", "5TH")}


@pytest.mark.parametrize("form", FORMS)
@pytest.mark.parametrize("n", sorted(WORDS))
def test_every_way_to_print_a_level_names_it(form, n):
    w, W, o = WORDS[n]
    assert K.floors_of(form.format(n=n, w=w, W=W, o=o)) == (f"LEVEL_{n}",)


def test_a_plan_of_several_levels_names_levels_and_in_a_set_of_levels_their_floors():
    from lib import plan_title_floors as TF
    for t in ("2ND & 3RD LEVEL PLAN", "2ND LEVEL AND 3RD LEVEL PLAN", "SECOND AND THIRD LEVEL PLAN"):
        assert K.floors_of(t) == ("LEVEL_2", "LEVEL_3"), t
        assert K.floors_of(t + TF.COUNTS_IN_LEVELS) == ("FLOOR_2", "FLOOR_3"), t


@pytest.mark.parametrize("title", ["2ND FLOOR & 3RD LEVEL PLAN", "2ND LEVEL & 3RD FLOOR PLAN", "2ND LEVEL 3 PLAN", "LEVEL 2 - 3RD FLOOR PLAN"])
def test_two_names_in_one_title_are_not_read_as_one_floor(title):
    assert K.floors_of(title) == ()


def _job(title):
    pages = [{"page_id": f"{d}{f}", "sheet_number": f"{d}-10{i}", "sheet_title": title(f, d), "discipline": None}
             for d in "AS" for i, f in enumerate((1, 2, 3))]
    lv = K.floors_of(title(2, "S"))[0]
    return {"pages": pages, "structure": [{"level": lv, "s_sheet": {"sheet_title": title(2, "S")}, "polygon_a": [[0.0, 1.0], [2.0, 1.0]]}],
            "sleeves": [{"floor": K.floor_keys(title(2, "S"))[0]}]}


def test_a_set_that_counts_in_levels_gets_the_same_floors_as_one_that_counts_in_floors():
    a = R._one_numbering(_job(lambda n, d: f"LEVEL {n} PLAN"))
    b = R._one_numbering(_job(lambda n, d: f"FLOOR {n} PLAN"))
    for j in (a, b):
        assert [K.floor_keys(p["sheet_title"]) for p in j["pages"][:3]] == [["1"], ["2"], ["3"]]
        assert j["structure"][0]["level"] == "FLOOR_2" and j["sleeves"][0]["floor"] == "2"
        assert K.floors_of(j["structure"][0]["s_sheet"]["sheet_title"]) == ("FLOOR_2",)
    assert a["pages"][1]["sheet_title"].startswith("LEVEL 2 PLAN")          # what the sheet prints is kept
    assert a["structure"][0]["polygon_a"] == [[0.0, 1.0], [2.0, 1.0]]


def test_a_set_that_uses_both_keeps_them_apart():
    j = _job(lambda n, d: f"LEVEL {n} PLAN" if d == "S" else f"FLOOR {n} PLAN")
    before = copy.deepcopy(j)
    assert R._one_numbering(j) == before


def test_a_set_of_floors_is_handed_on_as_it_is():
    j = _job(lambda n, d: f"FLOOR {n} PLAN")
    assert R._one_numbering(j) is j


def test_no_sentence_carries_the_internal_mark_of_such_a_set():
    """A reason quotes the title it is about; the mark that says "this set counts in levels" is the program's own."""
    from lib import plan_title_floors as TF
    j = R._one_numbering(_job(lambda n, d: f"LEVEL {n} PLUMBING PLAN"))
    t = j["pages"][1]["sheet_title"]
    res = K.as_printed({"not_checked": [{"why": K.not_the_floor_plan_why("A-101", t), "line": f"{t}: not compared"}], "pages": [{"sheet_title": t}],
                        "at": [(1.5, 2.0)]})
    said = res["not_checked"][0]
    assert "('LEVEL 2 PLUMBING PLAN')" in said["why"] and said["line"] == "LEVEL 2 PLUMBING PLAN: not compared"
    assert TF.COUNTS_IN_LEVELS not in said["why"] + said["line"]
    assert K.floors_of(res["pages"][0]["sheet_title"]) == ("FLOOR_2",) and res["at"] == [(1.5, 2.0)]


def test_floors_are_said_one_way_and_never_as_a_program_key():
    from lib import plan_clash_concrete as X, plan_clash_holes as H, plan_clash_rooms as RM, plan_clash_steel as ST
    fl = ["roof", "level_2", "3", "cellar", "sub_cellar"]
    for said in (C.floors_words(fl), X.floor_words_list(fl), RM._floors(fl), ST._said(fl)):
        assert "_" not in said and "level 2" in said and "the level" not in said, said
    assert X.floor_words("level_2") == "level 2" and H._floor_txt("level_2") == "level 2"
    order = ["cellar", "1", "2", "level_3", "4", "10", "roof", "bulkhead"]
    for rank in (H.floor_rank, X._floor_rank):
        assert sorted(reversed(order), key=rank) == order
    assert ST._floors(reversed(order)) == order


# ── the plan of a floor drawn for one kind of work ──
def _a(no, title):
    return {"page_id": no, "sheet_number": no, "sheet_title": title}


@pytest.mark.parametrize("work", ["CONSTRUCTION", "PARTITION", "DIMENSION"])
def test_a_plan_drawn_for_the_work_is_that_floors_plan(work):
    pages = [_a("A-102", f"2ND FLOOR {work} PLAN"), _a("A-103", f"THIRD FLOOR {work} PLAN")]
    got, _ = K.floor_plans_by_floor(pages)
    assert {f: [p["sheet_number"] for p in ps] for f, ps in got.items()} == {"2": ["A-102"], "3": ["A-103"]}
    assert K.not_whole_why("A-102", pages[0]["sheet_title"]) is None and K.other_purpose_why("A-102", pages[0]["sheet_title"]) is None


def test_of_several_plans_of_a_floor_one_is_preferred_and_said():
    pages = [_a("A-302", "2ND FLOOR DIMENSION PLAN"), _a("A-202", "2ND FLOOR PARTITION PLAN"), _a("A-102", "2ND FLOOR CONSTRUCTION PLAN")]
    got, picks = K.floor_plans_by_floor(pages)
    assert [p["sheet_number"] for p in got["2"]] == ["A-102"]
    assert "the construction 2nd floor plan" in picks[0]["why"] and "A-202" in picks[0]["why"] and "A-302" in picks[0]["why"]
    got, _ = K.floor_plans_by_floor(pages + [_a("A-002", "2ND FLOOR PLAN")])
    assert [p["sheet_number"] for p in got["2"]] == ["A-002"]
    assert K.plan_for(pages, "A", "2")[0]["sheet_number"] == "A-102"
    from lib import plan_structural as PS
    pairs = PS.pair_by_level(pages + [_a("S-102", "2ND FLOOR FRAMING PLAN")])
    assert [p["a"]["sheet_number"] for p in pairs["pairs"]] == ["A-102"], pairs


@pytest.mark.parametrize("word", ["ENLARGED", "PARTIAL", "REFLECTED CEILING", "FINISH", "DETAIL"])
def test_a_plan_of_a_part_or_a_ceiling_is_not_the_floors_plan(word):
    assert not K.floor_plans_by_floor([_a("A-102", f"2ND FLOOR {word} PLAN")])[0] or K.not_whole_why("A-102", f"2ND FLOOR {word} PLAN")


def test_a_comparison_that_could_not_run_names_the_step_and_the_drawings():
    s, a = _a("S-102", "2ND FLOOR FRAMING PLAN"), _a("A-101", "AREA PLAN WEST")
    why = K.no_structure_why([("filed", [s, a])], {})
    assert "no architect's plan with a floor in its title was found" in why and "A-101" in why
    why = K.no_structure_why([("filed", [_a("S-1", "FRAMING PLAN X"), _a("A-101", "2ND FLOOR PLAN")])], {})
    assert "no structural plan with a floor in its title was found" in why and "S-1" in why
    why = K.no_structure_why([("filed", [s, _a("A-101", "2ND FLOOR PLAN")])], {"filed": {"summary": {"refused": [{"reason": "S-102: two plans"}]}}})
    assert "S-102: two plans" in why
    assert K.no_structure_why([("filed", [_a("A-101", "2ND FLOOR PLAN")])], {}) is None


def test_the_scale_is_read_before_anything_is_measured(monkeypatch):
    """A steel building's plan has no concrete, only a shape nobody could read: its scale is printed, so the list must not say it could not be read."""
    from lib import plan_clash as C
    from lib import plan_clash_run as RUN
    from lib import plan_sleeves as SL
    arch = {"page_id": "a1", "sheet_number": "A-101", "sheet_title": "1ST FLOOR PLAN", "file_id": "x", "file_name": "x.pdf", "page_number": 1}
    frame = {"page_id": "s1", "sheet_number": "S-101", "sheet_title": "1ST FLOOR FRAMING PLAN", "file_id": "x", "file_name": "x.pdf", "page_number": 2}
    reg = {"usable": True, "wall_check": True, "independently_confirmed": True, "dx": 0.0, "dy": 0.0, "max_in": 1.0, "rms_in": 0.5}
    skip = {"track": "filed", "a_sheet": arch, "s_sheet": frame, "levels": ["FLOOR_1"], "registration": reg,
            "areas": [{"box": [100, 100, 130, 130], "cells": [[100, 100, 130, 130]], "style": "dots"}]}
    job = {"structure": [], "plumbing": [], "pages": [arch, frame], "sleeves": [], "redraw": [], "sleeve_sheets": [], "scales": {}, "skips": [skip],
           "facts": {"labels": {}, "dates": {}, "notes": []}, "walls": [], "areas": [], "doors": [], "structure_results": {}, "by_track": [("filed", [arch, frame])],
           "page_tracks": {"a1": "filed", "s1": "filed"}, "floor_tracks": {"a1": "filed", "s1": "filed"}, "pair_refusals": []}

    class Pg:
        def close(self):
            pass
    said = lambda out: [n for n in out["result"]["not_checked"] if "scale could not be read" in str(n)]
    monkeypatch.setattr(SL, "page_scale", lambda pg: (1.5, "printed"))
    monkeypatch.setattr(C, "more_checks", lambda *a, **k: {"items": [], "lines": []})
    assert said(RUN.compare(job, lambda p: Pg())) == []
    monkeypatch.setattr(SL, "page_scale", lambda pg: (None, "none printed"))
    assert len(said(RUN.compare(job, lambda p: Pg()))) == 1             # and a plan that prints none is still named


@pytest.mark.parametrize("shape", [False, True])
def test_a_shape_nobody_could_read_does_not_undo_a_steel_floors_check(shape):
    """One unread shape on a steel plan is named; the frame that was read and compared stays compared."""
    from lib import plan_clash as C
    from tests import test_clash_steel_buildings as T
    st, pl = T.base()
    for f in "123":
        st += [T.member("beam", f, (100, 100, 300, 108)), T.member("shear_wall", f, (500, 100, 506, 200), "SW 1")]
        pl += [T.pipe(f, 200, 104, "S-3"), T.pipe(f, 503, 150, "S-4")]
    pages = [dict(r(f), file_id="x", page_number=1, file_name="x.pdf") for f in "123" for r in (T.a_ref, T.p_ref, T.s_ref)]
    reg = next(r["registration"] for r in st if r.get("registration"))
    skips = [{"track": "filed", "a_sheet": T.a_ref(f), "s_sheet": T.s_ref(f), "levels": [f"FLOOR_{f}"], "registration": reg, "elements": 4,
              "areas": [{"box": [800, 800, 830, 830], "cells": [[800, 800, 830, 830]], "style": "dots"}]} for f in "123"] if shape else []
    res = C.check_gated(st, pl, pages, scales={T.a_ref(f)["page_id"]: 1.5 for f in "123"}, skips=skips, page_tracks={p["page_id"]: "filed" for p in pages})
    rows = [r for r in res["floors"] if r["floor"] in "123"]
    assert len(rows) == 3 and all(r["status"] != "not_checked" and "against the structural walls and frames" in r["text"] for r in rows), [r["text"] for r in rows]
    assert not [c for c in res.get("coverage") or [] if "nothing is compared with structure" in str(c)]
