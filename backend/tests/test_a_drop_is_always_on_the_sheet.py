"""A PIPE MARKED DROP IS NEVER JUST LEFT OUT: it is a hole to confirm, or a thin broken ring "DROP, no hole" with the sheets that show it, or a line of the list where
no pipe was found. Those that nothing settles are one question for the whole set, and its answer is kept with who gave it (lib.plan_drops, lib.plan_sleeve_drop_sheet)."""
from __future__ import annotations

import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_a_drop_ends_at_its_fixture as D  # noqa: E402
import test_sleeve_shop_drawing_places as T  # noqa: E402
from lib import plan_drops as DR  # noqa: E402
from lib import plan_sleeve_compare as C  # noqa: E402
from lib import plan_sleeve_drop_sheet as DP  # noqa: E402
from lib import plan_sleeve_places as P  # noqa: E402
from lib import plan_riser_tags as RT  # noqa: E402
from lib import plan_sleeve_said as SD  # noqa: E402
from lib import plan_sleeve_sheet as H  # noqa: E402
from lib import plan_sleeve_store as SV  # noqa: E402

AT = "2026-12-30T15:00:00+00:00"


def drop(f, tag, x, note="CW DROP", service="cold water"):
    return T.riser(f, tag, service, x, 100, note)


#: three pipes on two floors that nothing settles: their diagram draws them, and the app could not read where they end
ROWS = [*D.LOW, drop("2", "P-1", 100), drop("2", "P-2", 200), drop("3", "P-1", 100)]
LOST = [D.unread("P-1", "P-2", service="cold water")]


def build(person=None, rows=ROWS, sheets=LOST, **k):
    said = {a["id"]: a["value"] for a in (person or {}).get("answers") or () if a["value"] != SV.NOT_SURE}
    return T.build(rows, riser_sheets=sheets, answers={**said, SD.KEY: SD.records(person or {})}, **k)


def asked(docs):
    return {f: q for f, d in docs.items() for q in d["questions"] if q["id"].split(":")[0] == "drops"}


def answer(docs, value, person=None):
    q = next(iter(asked(docs).values()))
    return SV.with_answer(person, q, q["id"], value, "Pat", AT, "2")


def rings(d):
    return [(r["tag"], r["state"]) for r in DP.rows_of(d)]


def test_all_the_drops_that_nothing_settles_are_one_question_with_every_place():
    docs = build()
    qs = asked(docs)
    assert set(qs) == {"2", "3"} and len({q["id"] for q in qs.values()}) == 1
    q = qs["2"]
    assert q["text"] == "3 pipes on floors 2 and 3 are marked DROP. Do they end at the fixtures?"
    assert [(c["floor"], c["tag"], c["line"], c["sheet"]) for c in q["choices"]] == [("2", "P-1", "CW DROP", "P-102"), ("2", "P-2", "CW DROP", "P-102"), ("3", "P-1", "CW DROP", "P-103")]
    assert [len(qs[f]["sleeve_nos"]) for f in "23"] == [2, 1] and all(len(d["sleeves"]) == n for d, n in ((docs["2"], 2), (docs["3"], 1)))
    assert not [t for d in docs.values() for t in d["trouble"] if "DROP" in t["text"] or "drop" in t["text"]]              # no question to the engineer beside it


def test_yes_draws_them_all_as_drops_with_the_name_and_the_day():
    docs = build(answer(build(), "yes"))
    assert not asked(docs) and [rings(docs[f]) for f in "23"] == [[("P-1", "person"), ("P-2", "person")], [("P-1", "person")]] and not docs["2"]["sleeves"]
    assert T.why(docs["2"], "P-1") == "CW DROP on P-102: ends at the fixture, so no hole; confirmed by Pat, December 30, 2026"
    assert docs["2"]["counts"]["drops"] == 2 and docs["2"]["counts"]["not_placed"] == build()["2"]["counts"]["not_placed"] and docs["2"]["counts"]["placed"] == 0


def test_yes_to_all_of_them_needs_every_place_on_the_screen():
    docs = build()
    q = asked(docs)["2"]
    ids = [c["id"] for c in q["choices"]]
    for looked in ([], ids[:2]):
        with pytest.raises(ValueError, match=f"^{len(looked)} of 3 looked at"):
            SV.with_answer(None, q, q["id"], "yes", "Pat", AT, "2", looked)
    said = SV.with_answer(None, q, q["id"], "yes", "Pat", AT, "2", ids)
    assert not asked(build(said)) and "not_looked_at" not in said["answers"][0]
    assert SV.with_answer(None, q, q["id"], "not_sure", "Pat", AT, "2", [])["answers"][0]["value"] == "not_sure"


def test_not_all_says_nothing_of_a_place_that_nobody_opened():
    """The second pipe is marked as going on, the first was looked at, the one on the next floor was not: that one keeps its hole and is asked about again."""
    docs = build()
    q = asked(docs)["2"]
    ids = [c["id"] for c in q["choices"]]
    said = SV.with_answer(None, q, q["id"], [ids[1]], "Pat", AT, "2", ids[:1])
    got = build(said)
    assert [rings(got[f]) for f in "23"] == [[("P-1", "person")], []] and [len(got[f]["sleeves"]) for f in "23"] == [1, 1]
    again = asked(got)
    assert {f: [(c["floor"], c["tag"]) for c in a["choices"]] for f, a in again.items()} == {"3": [("3", "P-1")]}
    line, = SV.floor_payload(got["2"], said, list(got.values()))["answered"]
    assert (line["value"], line["of"], line["open"]) == ([ids[1]], 3, 1)
    assert [a["open"] for a in SV.floor_payload(got["3"], said)["answered"]] == [1]
    left = SV.with_answer(said, again["3"], again["3"]["id"], "not_sure", "Sam", AT, "3", [])
    settled = build(said, sheets=[*LOST, dict(D.ended("cold water"), sheet="P-502")])                    # a diagram that was read since takes P-1 through the 3rd floor: nobody is asked
    assert not asked(settled) and "open" not in SV.floor_payload(settled["2"], said, list(settled.values()))["answered"][0]
    then = SV.with_answer(said, again["3"], again["3"]["id"], "yes", "Sam", AT, "3", [c["id"] for c in again["3"]["choices"]])
    assert not asked(build(then)) and rings(build(then)["3"]) == [("P-1", "person")] and rings(build(then)["2"]) == [("P-1", "person")]
    for person in (then, left):                                                                       # that place has its answer: it is not open any more
        now = build(person)
        assert ["open" in a for a in SV.floor_payload(now["2"], person, list(now.values()))["answered"]] == [False, False]


SAID = [("ends", [*ROWS, drop("1", "P-1", 100, "CW DN")], LOST, ["No longer counts for P-1 on the 2nd floor and P-1 on the 3rd floor: P-101 below draws this riser too."]),
        ("ends", ROWS, [*LOST, D.diagram(("P-2", "cold water", ["3", "2"], []), services=("cold water",), sheet="P-502")], ["No longer counts for P-2 on the 2nd floor: P-502 takes it through this floor.",
                                                                                                                                                    "No longer counts for P-1 on the 3rd floor: P-502 also has P-2, not on this plan."]),
        ("ends", [*ROWS[:-2], drop("2", "P-2", 200, "CW DN"), ROWS[-1]], LOST, ['No longer counts for P-2 on the 2nd floor: the plan now says "CW DN" there.']),
        ("ends", [*ROWS[:-2], ROWS[-1]], LOST, ["No longer counts for cold water on the 2nd floor: no pipe marked DROP stands there now."]),
        ("ends", ROWS, [D.unread("P-2", service="cold water"), D.diagram(("P-1", "cold water", [], [("3", "above")]), services=("cold water",), sheet="P-502")], ["No longer counts for P-1 on the 2nd floor: P-502 does not show its end."]),
        ("ends", ROWS, LOST, None), ("through", ROWS, LOST, None),
        ("through", ROWS, [D.unread("P-1", service="cold water"), D.ended("cold water", "P-2")], ["No longer counts for P-2 on the 2nd floor: riser diagram P-501 ends it on this floor.",
                                                                                                                          "No longer counts for P-1 on the 3rd floor: P-501 also has P-2, not on this plan."])]


@pytest.mark.parametrize("said, rows, sheets, aside", SAID)
def test_an_answer_that_a_new_reading_sets_aside_says_so_in_the_list(said, rows, sheets, aside):
    docs = build()
    ids = [c["id"] for c in asked(docs)["2"]["choices"]]
    person = answer(docs, "yes" if said == "ends" else [ids[1]])
    new = build(person, rows=rows, sheets=sheets)
    for f in "23":
        line = SV.floor_payload(new[f], person, list(new.values()))["answered"][0]
        assert line.get("aside") == aside and line["value"] == person["answers"][0]["value"], line.get("aside")


def test_the_engineer_is_told_when_a_drawing_goes_against_what_a_person_said():
    docs = build()
    person = answer(docs, "yes")
    assert not [t for d in build(person).values() for t in d["trouble"]]
    new = build(person, sheets=[*LOST, D.diagram(("P-2", "cold water", ["3", "2"], []), services=("cold water",), sheet="P-502")])
    said = [t["text"] for t in new["2"]["trouble"] if "Pat" in t["text"]]
    assert said == ["Sleeve 1: Pat said on December 30, 2026 that P-2 ends here. That no longer counts, and its hole is drawn: P-502 takes it through this floor. Which is right?"], said
    assert not [t for t in build(answer(docs, [asked(docs)["2"]["choices"][1]["id"]]), sheets=[*LOST, dict(D.ended("cold water", "P-2"), sheet="P-502")])["2"]["trouble"] if "Pat" in t["text"]]      # no hole there


def test_another_tag_that_may_name_the_riser_is_not_called_its_second_place():
    for other, says in (("P-1-2", "may name"), ("P-1/P-3", "names"), ("P-1 THRU 3", "names")):
        s, = [s for s in build(rows=[*TWO[:-1], drop("2", "P-1-1" if other == "P-1-2" else "P-1", 100), T.riser("2", other, CW, 400, 200, "CW UP & DN")], sheets=LOST_1)["2"]["sleeves"] if s["tag"] in ("P-1", "P-1-1")]
        text = " | ".join(D.whole(s))
        assert f"{says} this riser too, " in text and "second place" not in text and "two places" not in " | ".join(s["doubt"]), (other, text)


def test_not_all_keeps_the_holes_of_the_marked_ones_and_not_sure_keeps_every_hole():
    docs = build()
    ids = [c["id"] for c in asked(docs)["2"]["choices"]]
    got = build(answer(docs, [ids[1]]))
    s, = got["2"]["sleeves"]
    assert s["tag"] == "P-2" and s["passes"]["text"].endswith("and Pat said on December 30, 2026 that it goes on through the 2nd floor slab") and not [c for c in s["doubt"] if "DROP" in c]
    assert rings(got["2"]) == [("P-1", "person")] and rings(got["3"]) == [("P-1", "person")] and not asked(got)
    person = answer(docs, "not_sure")
    left = build(person)
    assert len(left["2"]["sleeves"]) == 2 and all(any("may end here" in c for c in s["doubt"]) for s in left["2"]["sleeves"]) and not SV.floor_payload(left["2"], person)["questions"]
    for bad in ([], "no", "all", ["nobody"]):
        with pytest.raises(ValueError):
            answer(docs, bad)


def test_an_answer_is_of_the_places_it_was_asked_for_and_never_goes_against_a_drawing():
    person = answer(build(), "yes")
    more = build(person, rows=[*ROWS, drop("3", "P-2", 200)])
    q = asked(more)["3"]
    assert [(c["floor"], c["tag"]) for c in q["choices"]] == [("3", "P-2")] and rings(more["3"]) == [("P-1", "person")] and q["text"].startswith("1 pipe on the 3rd floor is marked DROP. Does it end")
    up = build(person, rows=[*ROWS, T.riser("1", "P-1", "cold water", 100, 100, "CW UP")])
    assert "P-1" in T.tags(up["2"]) and any("should say DN" in t["text"] for t in up["2"]["trouble"])


@pytest.mark.parametrize("rows, sheets", [
    ([*D.LOW, T.riser("1", "P-8", "cold water", 101, 100, "CW UP"), drop("2", "P-1", 100)], [D.ended("cold water")]),          # the sheets speak against one another
    ([*D.LOW, drop("2", "P-1", 100, "CW DROP TO CELLAR")], LOST),                                                             # the note itself says more
    (D.LOW + D.row_of("2", "P-4", 100, ["V UP & DN", "S UP & DN", "CW DROP"]), LOST)])                                       # which pipe of the row it is comes first
def test_the_question_is_not_asked_where_a_person_could_not_settle_it_by_it(rows, sheets):
    d = build(rows=rows, sheets=sheets)
    assert not asked(d) and d["2"]["sleeves"] and any("may end here" in c for s in d["2"]["sleeves"] for c in s["doubt"])


def test_a_pipe_over_another_riser_is_told_to_the_engineer_with_both_numbers():
    d = build(rows=[*D.LOW, T.riser("1", "P-8", "cold water", 101, 100, "CW UP"), drop("2", "P-1", 100)], sheets=[D.ended("cold water")])["2"]
    t, = [t for t in d["trouble"] if t["kind"] == "label"]
    assert t["text"].split(": ", 1)[1] == ('P-102 says "CW DROP" at riser P-1, and the 1st floor plan on P-101 sends riser P-8 up at the same place ("CW UP"). Are they one pipe with two numbers? '
                                           "If they are, it goes through this slab, and the note should say DN.")


@pytest.mark.parametrize("over", [[drop("3", "P-7", 400)], []])                                      # with a plan of the floor over it, and with none
def test_a_drop_that_ends_is_not_told_again_on_the_floor_over_it(over):
    """It hangs from the ceiling of its own floor: nothing of it comes up through the slab above."""
    rows = [*D.LOW, D.WATER, drop("2", "P-1", 100), *over, *(T.columns("3") if not over else [])]
    told = lambda docs, f: [n["reason"] for n in docs[f]["not_placed"] if n["tag"] == "P-1" and "the floor below" in n["reason"]] if f in docs else []             # noqa: E731
    more = {} if over else {"floors": "123", "named": ["3"]}
    for sheets, person in (([D.ended("cold water")], None), (LOST, answer(build(rows=rows, **more), "yes"))):
        docs = build(person, rows=rows, sheets=sheets, **more)
        assert rings(docs["2"])[0][0] == "P-1" and "3" in docs and not told(docs, "3"), told(docs, "3")
        assert not (docs["3"].get("ledger") or {}).get("open")


def test_a_drop_stands_in_every_file_and_on_a_layer_of_its_own():
    import io

    import ezdxf
    import fitz
    from lib import plan_sleeve_dxf as X, plan_sleeve_xlsx as W
    d = build(sheets=[D.ended("cold water")], rows=[*D.LOW, D.WATER, D.LOOKED, drop("2", "P-1", 100), T.riser("2", "S-1", "sanitary", 200, 100, '4" S DN')])["2"]
    assert rings(d) == [("P-1", "ends")] and T.tags(d) == ["S-1"]
    text = " ".join(" ".join(p.get_text() for p in fitz.open(stream=H.pdf([d], {}), filetype="pdf")).split())
    assert "DR-1 P-1 DROP, no hole" in text and DP.TITLE in text and "riser diagram P-501 ends it on this floor" in text and "1 drop without a hole" in text
    file = X.dxf(d)
    cad = ezdxf.read(io.StringIO((file.decode("utf-8") if isinstance(file, bytes) else file).replace("\r\n", "\n")))
    ring, = cad.modelspace().query(f'CIRCLE[layer=="{DP.LAYER}"]')
    assert cad.layers.get(DP.LAYER).dxf.linetype == "DASHED" and any("DROP, no hole" in t.dxf.text for t in cad.modelspace().query("TEXT"))
    assert [r for r in W.workbook([d])["Drops, no hole"].values if r[1] == "DR-1"] == [("2nd floor", "DR-1", "P-1", "cold water", "CW DROP", "P-102", "none", "P-102, P-501", "riser diagram P-501 ends it on this floor")]
    got = SV.floor_payload(d, {})
    assert [(r["no"], r["riser"], r["check"]) for r in got["drops"]] == [("DR-1", "P-1", False)] and not [g for g in got["settled"] + got["not_placed"] if "P-1" in g["names"]]


def test_a_floor_with_drops_alone_has_a_sheet_and_a_floor_without_has_nothing_of_them():
    import fitz
    d = build(rows=[*D.LOW, drop("2", "P-1", 100)], sheets=[D.ended("cold water")])["2"]
    assert not d["sleeves"] and not SV.nothing_to_draw(d)
    assert "DR-1" in " ".join(p.get_text() for p in fitz.open(stream=H.pdf([d], {}), filetype="pdf"))
    bare = T.build([T.riser("2", "S-1", "sanitary", 200, 100, '4" S DN')])["2"]
    assert "DROP" not in " ".join(p.get_text() for p in fitz.open(stream=H.pdf([bare], {}), filetype="pdf")) and not SV.floor_payload(bare, {})["drops"]


def test_the_screen_pages_through_the_question_riser_by_riser():
    docs = build()
    all_ = list(docs.values())
    q, = [q for q in SV.floor_payload(docs["3"], {}, all_)["questions"] if q["kind"] == "drops"]
    assert [(c["n"], c["floor"], c["riser"]) for c in q["choices"]] == [(1, "2nd floor", "P-1"), (2, "2nd floor", "P-2"), (3, "3rd floor", "P-1")]
    assert [(p["n"], p["floor"], p["sheet"], p["name"]) for p in q["pages"]] == [([1], "2nd floor", "P-102", "P-1"), ([2], "2nd floor", "P-102", "P-2"), ([3], "3rd floor", "P-103", "P-1")]
    for view, qid in (("drops", ""), ("drops", q["id"])):
        ps = SV.pages_of(all_, docs["3"], view, qid)
        assert [(p["page_id"], [x["n"] for x in p["places"]], p["note"] and p["lines"]) for p in ps] == [("P-102", [1], ["CW DROP"]), ("P-102", [2], ["CW DROP"]), ("P-103", [3], ["CW DROP"])]


def test_the_jobs_own_sleeve_sheet_with_a_hole_where_a_drop_ends_is_named_and_changes_nothing():
    d = build(rows=[*D.LOW, drop("2", "P-1", 100), T.riser("2", "S-1", "sanitary", 200, 100, '4" S DN')], sheets=[D.ended("cold water")])["2"]
    was = repr(d["sleeves"])
    at = DP.rows_of(d)[0]["at_pt"]
    hole = {"record_type": "sleeve", "floor": "2", "system": "dcw", "printed_size_in": 3.0, "a_sheet": {"page_id": d["frame"]["a_page_id"]}, "footprint_arch": {"x": at[0], "y": at[1]},
            "sheet": {"sheet_number": "SL-1", "sheet_title": "SLEEVE PLAN"}, "registration": {"rms_in": 0.0}}
    got = C.compare(d, [hole])
    assert [x["text"] for x in got["disagree"] if x["kind"] == "drop"] == ["DR-1 P-1: that sheet has a 3\" hole where this drawing ends the pipe marked DROP: check it"] and repr(d["sleeves"]) == was
    assert not [x for x in C.compare(d, [dict(hole, footprint_arch={"x": at[0] + 60 * T.PPI, "y": at[1]})])["disagree"] if x["kind"] == "drop"]


# ── what was not read hides no sign ─────────────────────────────────────────

CW, THREE_ONE = "cold water", {"3": 100.0, "1": 300.0}
UP_1, DN_1 = drop("1", "P-1", 100, "CW UP"), drop("1", "P-1", 100, "CW DN")
FAR = dict(T.riser("1", "P-8", "sanitary", 40, 40, "S UP"), placement_refused="no walls")
TWO = [*D.LOW, D.WATER, drop("2", "P-1", 100)]
LOST_1 = [D.unread("P-1", service=CW)]


def dia(*risers, sheet="P-501", **k):
    return D.with_(D.diagram(*risers, services=(CW,), sheet=sheet), **k)


def with_together(s, g):
    s["diagrams"][0]["together"] = [g]
    return s


SIGNS = {
    "its riser, whose service was not read, on the floor under a line that was not read": (TWO, [dia(("P-1", None, ["3", "1"], []), lines=THREE_ONE)], "2", "riser diagram P-501 draws a pipe of this riser on the 1st floor"),
    "a number no plan has, over and under a line that was not read": (TWO, [*LOST_1, dia(("P-7X", CW, ["3", "1"], []), sheet="P-502", lines=THREE_ONE)], "2",
                                                                       "riser diagram P-502 takes the cold water of P-7X past this floor, and no plan of the floor has that number"),
    "no end, and on under another number": (TWO, [dia(("P-1", CW, ["3"], []), goes_on=["P-3"])], "2", "riser diagram P-501 takes this pipe on under P-3"),
    "no end at a line that was read": (TWO, [dia(("P-1", CW, ["3"], []))], "2", "riser diagram P-501 shows this riser, and not where its cold water ends"),
    "no end at a line that was read, and it is drawn on the floor below": (TWO, [dia(("P-1", CW, ["3", "1"], []))], "2", "riser diagram P-501 draws this pipe on the 1st floor"),
    "two ends, and it is drawn on the floor below": (TWO, [dia(("P-1", CW, ["3", "1"], []), stops=[{"floor": "2", "how": "above", "pipes": 2}])], "2", "riser diagram P-501 draws this pipe on the 1st floor"),
    "two ends": (TWO, [dia(("P-1", CW, ["3"], []), stops=[{"floor": "2", "how": "above", "pipes": 2}])], "2", "riser diagram P-501 draws 2 pipes of this riser side by side there"),
    "a size of it under this floor": (TWO, [dia(("P-1", CW, ["3"], []), sizes=[{"from": "1", "to": "2", "inches": 2.0, "text": '2"', "y": 250.0}])], "2",
                                      'riser diagram P-501 prints 2" at this riser between the 1st floor and the 2nd floor'),
    "a size of it under a line that was not read": (TWO, [dia(("P-1", None, ["3"], []), lines=THREE_ONE, sizes=[{"from": None, "to": "1", "inches": 2.0, "text": '2"', "y": 350.0}])], "2",
                                                    'riser diagram P-501 prints 2" at this riser under the 1st floor'),
    "DN on a plan that could not be laid": ([*TWO, dict(DN_1, placement_refused="no walls")], LOST_1, "2", 'the 1st floor plan on P-101 draws this riser ("CW DN")'),
    "DN on a plan that has another mark that could not be laid": ([*TWO, FAR, DN_1], LOST_1, "2", 'the 1st floor plan on P-101 draws this riser ("CW DN")'),
    "DN on a plan nobody searched": ([D.LOW[0], D.WATER, TWO[-1], DN_1], LOST_1, "2", 'the 1st floor plan on P-101 draws this riser ("CW DN")'),
    "another riser at the place, on a plan nobody searched": ([D.LOW[0], D.WATER, TWO[-1], T.riser("1", "P-8", CW, 101, 100, "CW DN")], LOST_1, "2", 'the 1st floor plan on P-101 draws riser P-8 at this place ("CW DN")'),
    "drawn far from it on a plan nobody searched": ([D.LOW[0], D.WATER, TWO[-1], T.riser("1", "P-1", CW, 250, 100, None)], LOST_1, "2", "the 1st floor plan on P-101 draws this riser"),
    "UP two floors down, and no plan between": ([drop("3", "P-1", 100), UP_1, D.LOOKED], LOST_1, "3", 'the 1st floor plan on P-101 sends this riser up ("CW UP")'),
    "UP two floors down, no plan between and no diagram": ([drop("3", "P-1", 100), UP_1, D.LOOKED], [], "3", 'the 1st floor plan on P-101 sends this riser up ("CW UP")'),
    "UP two floors down, and nothing on the plan between": ([drop("3", "P-1", 100), T.riser("2", "P-9", CW, 300, 200, "CW UP & DN"), UP_1, D.LOOKED], LOST_1, "3", 'the 1st floor plan on P-101 sends this riser up ("CW UP")'),
    "UP and DN two floors down, and the diagrams were not kept": ([drop("3", "P-1", 100), drop("1", "P-1", 100, "CW UP & DN"), D.LOOKED, D.WATER], None, "3", 'the 1st floor plan on P-101 sends this riser up ("CW UP & DN")')}


def tagged(f, printed=None, tag=None, x=250, note="CW DN", **k):
    """A pipe of a lower plan whose tag is written in any way; `printed`: as the second reader reads the ring ("1,4")."""
    q = T.riser(f, tag, CW, x, 100, note, tag_at=(200.0, 77.0), **k)
    return q if printed is None else dict(q, pipe_systems=[CW], system=CW)


def names(*lists, tags=()):
    return {"pipe_names": {T.riser(f, None, None, 0, 0, None)["plumbing_page_id"]: {"tags": [{"at": [200.0, 77.0], "tag": t} for t in tags], "lists": [{"at": [200.0, 77.0], "letters": "P", "printed": p, "members": RT.members(p)} for p in lists]} for f in "1"}}


#: a tag names the riser in any of these ways, or may name it: (how it is printed, what is said of it)
WAYS = {"P-01": "this riser", "P 1": "this riser", "P-1-4": "riser P-1-4, which may be this riser,", "P-1-16": "riser P-1-16, which may be this riser,", "P-1/4": "riser P-1/4, which names this riser with others,",
        "P 1 & 4": "riser P 1 & 4, which names this riser with others,", "P-1A": "riser P-1A, which may be this riser,", "P 1,4": "riser P 1,4, which names this riser with others,",
        "P 1-3,9": "riser P 1-3,9, which may be this riser,"}
SIGNS.update({f"the tag {t} on the floor below": ([*TWO, tagged("1", tag=t)], LOST_1, "2", f'the 1st floor plan on P-101 draws {w} ("CW DN")') for t, w in WAYS.items()})
SIGNS.update({f"the tag {t} on the floor below, whose pipe was not found": ([*TWO, tagged("1", tag=t, placement_refused="no walls")], LOST_1, "2", f'the 1st floor plan on P-101 draws {w} ("CW DN")') for t, w in WAYS.items()})
SIGNS.update({f"the list {p}, read by the second reader, {how}": ([*TWO, tagged("1", p, **k)], LOST_1, "2", f'the 1st floor plan on P-101 draws {WAYS[f"P {p}"]} ("CW DN")', names(p))
              for p in ("1,4", "1-3,9") for how, k in (("at a pipe", {}), ("with no pipe", {"placement_refused": "no walls"}))})
SIGNS["a number only the second reader read, with no pipe"] = ([*TWO, tagged("1", "", placement_refused="no walls")], LOST_1, "2", 'the 1st floor plan on P-101 draws this riser ("CW DN")', names(tags=["P-1"]))
SIGNS.update({f"the tag {t} on a riser diagram that takes it on": (TWO, [*LOST_1, dia((t, CW, ["3", "2", "1"], []), sheet="P-502")], "2", "riser diagram P-502 takes " + (f"the cold water of {t} through this floor, and no plan of the floor has that number" if "may be" in w else w[6:] + " through this floor")) for t, w in WAYS.items() if w != "this riser"})
SIGNS["a list on a riser diagram under this floor"] = (TWO, [*LOST_1, with_together(dia(("P-9", CW, [], [("3", "above")]), sheet="P-502"), {"letters": "P", "numbers": ["1", "4"], "service": CW, "storey": ["1", "2"], "at": [1, 1]})], "2",
                                                       "riser diagram P-502 runs this riser together with others (P 1,4) under this floor")
SIGNS["a size between the line under it and the line over it"] = (TWO, [dia(("P-1", CW, ["3"], []), lines=THREE_ONE, sizes=[{"from": "1", "to": "3", "inches": 2.0, "text": '2"', "y": 250.0}])], "2",
                                                                  'riser diagram P-501 prints 2" at this riser between the 1st floor and the 3rd floor, and has no line of the 2nd floor that could be read')


@pytest.mark.parametrize("name", list(SIGNS))
def test_a_sign_that_a_drop_goes_on_is_seen_whatever_else_was_not_read(name):
    """It is asked of nobody together with the others; its hole stays, to confirm, and the sign is named once."""
    rows, sheets, floor, sign, *more = SIGNS[name]
    docs = build(rows=rows, sheets=sheets, **(more[0] if more else {}))
    assert not asked(docs), name
    s, = [s for s in docs[floor]["sleeves"] if s["tag"] == "P-1"]
    said = " | ".join(D.whole(s))
    words = lambda c: len(next((c.replace(t, "P-1") for t in WAYS if " " in t and t in c), c).split())              # noqa: E731
    assert said.count(sign) == 1 and any("may end here" in c and words(c) <= 13 for c in s["doubt"]) and not rings(docs[floor]), said


def test_what_was_not_read_alone_is_asked_and_a_drop_of_its_own_on_a_lower_floor_is_no_sign():
    for sheets in (LOST_1, [], None):
        assert asked(build(rows=[*TWO[:-1], FAR, TWO[-1]], sheets=sheets)), sheets
        assert "3" in asked(build(rows=[drop("3", "P-1", 100), drop("1", "P-1", 100), D.LOOKED, D.WATER], sheets=sheets)), sheets


@pytest.mark.parametrize("tag", ["P-1", "P-01", "P 1"])
def test_a_diagram_that_takes_the_same_number_on_takes_the_pipe_on(tag):
    docs = build(rows=TWO, sheets=[*LOST_1, dia((tag, CW, ["3", "2", "1"], []), sheet="P-502")])
    assert not asked(docs) and "only riser diagram P-502 shows it going through the slab" in " | ".join(D.whole(docs["2"]["sleeves"][0]))


@pytest.mark.parametrize("rows, sheets, sign", [
    (TWO, [*LOST_1, dia(("P-1A", CW, ["2", "1"], []), sheet="P-502")], True),                                                                       # the plan says P-1 and the diagram P-1A: it may be that riser
    (TWO, [*LOST_1, dia(("P-1A", CW, ["2", "1"], []), ("P-1", "hot water", ["3"], []), sheet="P-502")], False),                                       # the diagram has both: two risers
    ([*TWO, T.riser("2", "P-1A", CW, 400, 200, "CW UP & DN")], [*LOST_1, dia(("P-1A", CW, ["2", "1"], []), sheet="P-502")], False)])                     # the plan has both
def test_a_letter_more_is_another_riser_only_where_one_drawing_has_both(rows, sheets, sign):
    s, = [s for s in build(rows=rows, sheets=sheets)["2"]["sleeves"] if s["tag"] == "P-1"]
    assert ("P-1A, which may be this riser" in " | ".join(D.whole(s))) == sign


def test_a_tag_of_several_pipes_without_a_service_says_nothing_of_one_of_them_and_a_lone_risers_does():
    """The row's tag stands on the floor below because its other pipe goes down there; nothing was read beside it, and no pipe was found."""
    low = dict(T.riser("1", "", None, 250, 100, None, tag_at=(200.0, 77.0), placement_refused="no walls"), pipe_systems=[], system=None, tag_system=None)
    for note, signs in ((["CW DROP"], True), (["S UP & DN", "CW DROP"], False)):
        rows = [*TWO[:-1], *D.row_of("2", "P-1", 100, note), TWO[-1], low] if len(note) > 1 else [*TWO, low]
        for s in build(rows=rows, sheets=LOST_1, **names(tags=["P-1"]))["2"]["sleeves"]:
            if s["service"] == CW or len(note) > 1:
                assert ("the 1st floor plan on P-101 draws this riser" in " | ".join(D.whole(s))) == signs, (note, D.whole(s))


def test_a_riser_of_its_number_that_comes_up_on_a_plan_that_could_not_be_laid_goes_through():
    docs = build(rows=[*TWO, dict(drop("1", "P-1", 100, "CW UP & DN"), placement_refused="no walls")], sheets=LOST_1)
    assert not asked(docs) and T.tags(docs["2"]) == ["P-1"] and not rings(docs["2"])


@pytest.mark.parametrize("seed", range(150))
def test_a_sign_at_any_place_with_anything_else_unread_is_never_asked(seed):
    """A sign at a random place of a set of four floors, and random parts of the rest that were not read."""
    r = random.Random(seed)
    order, at = "4321", r.randint(0, 2)
    floor, lower, upper = order[at], order[at + 1:], order[:at]
    ys = {f: 100.0 * (i + 1) for i, f in enumerate(order)}
    bad = D.unread("P-1", service=CW)
    clean = lambda f: [T.riser(f, "P-9", "sanitary", 300, 100, '4" S UP'), T.riser(f, "P-7", CW, 400, 200, "CW UP & DN"), T.ends(f, (500, 200, "sanitary", {}))]            # noqa: E731

    def sheet(q, name):
        s = D.diagram(("P-1", CW, [], []), services=(CW,), sheet=name)
        s["diagrams"][0]["floors"] = list(order)
        return D.with_(s, **{"lines": dict(ys), "tag": r.choice(["P-1", *WAYS]), **q})
    f = r.choice(lower)
    blind = {k: v for k, v in ys.items() if k != floor and r.random() < 0.8}
    kinds = [("lower", {"passes": [f], "service": r.choice([CW, None]), "lines": blind}), ("size", {"passes": list(upper), "sizes": [{"from": r.choice([None, *order[at + 2:]]) if f == order[-1] else order[order.index(f) + 1],
              "to": f, "inches": 1.0, "text": '1"', "y": ys[f] + 9}], "lines": blind}),
             ("no end", {"passes": list(upper)}), ("two", {"passes": list(upper), "stops": [{"floor": floor, "how": "above", "pipes": r.choice([2, 3])}]}),
             ("goes on", {"passes": list(upper), "goes_on": ["P-3"], "lines": blind}), ("through", {"passes": [floor], "service": None})]
    if upper:
        kinds.append(("stranger", {"tag": "P-7X", "passes": [r.choice(upper), f], "lines": blind}))
    note = r.choice(["CW UP", "CW DN", "CW UP & DN", None, "2\" CW DN"])
    plan = r.random() < 0.5
    sheets = [] if plan else [sheet(r.choice(kinds)[1], "P-501")]
    rows = [drop(floor, "P-1", 100)]
    for g in lower:
        have = r.choice([[], clean(g), clean(g)[:1], clean(g)[:2], [*clean(g), dict(T.riser(g, "P-8", "sanitary", 40, 40, "S UP"), placement_refused="no walls")]])
        if plan and g == f:
            have = [*have, T.riser(g, r.choice(["P-1", *WAYS]), CW, r.choice([100, 100, 250]), 100, note, **({"placement_refused": "no walls"} if r.random() < 0.4 else {}))]
        rows += have
    sheets += r.sample([dict(bad, sheet="P-502"), D.bare(CW), D.lost(CW, unread_tags=[{"read": "P-?", "services": [CW], "at": [1, 1]}]), {"sheet": "P-504", "title": None, "diagrams": [], "why": "it could not be opened"}], r.randint(0, 3))
    r.shuffle(sheets)
    r.shuffle(rows)
    docs = build(rows=rows, sheets=None if plan and not sheets and r.random() < 0.5 else sheets, floors="1234")
    assert floor in docs and not [c for q in asked(docs).values() for c in q["choices"] if c["floor"] == floor], (seed, plan, f, note)
    assert [s for s in docs[floor]["sleeves"] if s["tag"] == "P-1"] and not rings(docs[floor]), (seed, plan, f, note)


# ── a sheet that nobody read ────────────────────────────────────────────────

PAGES = [{"page_id": "R1", "sheet_number": "P-501", "sheet_title": "DOMESTIC WATER RISER DIAGRAM", "discipline": "PL", "file_name": "m.pdf", "page_number": 1},
         {"page_id": "R2", "sheet_number": "P-502", "sheet_title": "SANITARY RISER DIAGRAM", "discipline": "PL", "file_name": "m.pdf", "page_number": 2},
         {"page_id": "W1", "sheet_number": "P-101W", "sheet_title": "PARTIAL FIRST FLOOR WATER PIPING PLAN", "discipline": "PL", "file_name": "m.pdf", "page_number": 3}]


def test_a_riser_sheet_that_does_not_open_is_unread_and_not_absent():
    def shut(_ref):
        raise OSError("x")
    got = P.read_sheets(plumbing=[], structure=[], scales={}, pages=PAGES, open_page=shut)
    assert [(r["sheet"], r["diagrams"], r["why"]) for r in got["risers"]] == [("P-501", [], "it could not be opened"), ("P-502", [], "it could not be opened")]
    d = T.build([*D.LOW, D.WATER, drop("2", "P-1", 100)], riser_sheets=got["risers"])["2"]
    assert d["sleeves"][0]["doubt"][-1] == "CW DROP: may end here. P-501 could not be read" and "P-502" not in repr(D.whole(d["sleeves"][0]))      # the drains' diagram says nothing of water


def test_a_riser_sheet_the_set_names_and_no_reading_is_of_is_unread_in_the_sleeves_the_takeoff_and_the_3d():
    from lib import plan_takeoff_pipes as TP
    others = P.other_sheets(PAGES)
    rows = [*D.LOW, D.WATER, drop("2", "P-1", 100)]
    assert T.build(rows, riser_sheets=[], others=others, named=["2"])["2"]["sleeves"]
    held = {"risers": [], "scales": {"A1": T.PPI, "A2": T.PPI}, "titles": {}, "others": others}
    assert {r.tag: r for r in TP.read(held, rows)["risers"]}["P-1"].plan["2"]["drops"] == "called a drop on the plan, to confirm"
    assert DR.with_unopened(None, ["P-501"]) is None and DR.with_unopened([{"sheet": "P-501", "diagrams": []}], ["P-501"]) == [{"sheet": "P-501", "diagrams": []}]


def test_a_plan_of_the_floor_below_that_gave_nothing_is_said_and_stamps_nothing():
    """Its title names the floor, so no list of unnamed sheets has it: a second plan of a floor draws other pipes than the first."""
    told = DR.of_the_set(PAGES)
    assert [u["sheet"] for u in told["titled"]["1"]] == ["P-101W"]
    rows = [*D.LOW, D.WATER, drop("2", "P-1", 100)]
    assert T.build(rows, riser_sheets=[])["2"]["sleeves"] == []
    s, = T.build(rows, riser_sheets=[], others={"plumbing": told["titled"]})["2"]["sleeves"]
    assert "CW DROP: may end here. P-101W was not used" in s["doubt"]
    cold = [D.stored(r) if r["record_type"] == "stack" else r for r in [T.riser("1", "P-7", "cold water", 400, 200, "CW UP & DN"), D.LOOKED, *D.SAME, drop("2", "P-1", 100)]]
    of = lambda sets: [bool(r.get("drop")) for r in DR.stamp(cold, [], D.SCALES, None, sets) if r.get("tag_id") == "P-1"]                      # noqa: E731
    assert of(None) == [True] and of({cold[0].get("track"): told}) == [False]


@pytest.mark.parametrize("seed", range(60))
def test_no_drop_of_a_set_is_ever_missing_from_its_sheet(seed):
    """Any drops, any diagram, any floor below, any answer: each is a hole, a ring, or a line of the list."""
    r = random.Random(seed)
    rows, tags = [*D.LOW] if r.random() < 0.8 else [], []
    rows += [D.WATER] * (r.random() < 0.5)
    for k in range(r.randint(1, 5)):
        sv, w = r.choice(D.SUPPLY)
        tag = f"P-{r.randint(1, 4)}" if r.random() < 0.9 else None
        for f in r.sample("23", r.randint(1, 2)):
            rows.append(T.riser(f, tag, sv, 60 + 90 * k, 160, f"{w} DROP" + r.choice(["", "", "", " TO LAV", " TO CELLAR"])))
            tags.append((f, tag, 60 + 90 * k))
        if r.random() < 0.3:
            rows.append(T.riser("1", f"P-{r.randint(1, 6)}", sv, 60 + 90 * k + r.choice([0, 0, 8, 20]), 160, f"{w} UP"))
    sheets = r.choice([None, [], LOST, [D.ended("cold water")], [D.ended("gas"), D.ended("hot water", "P-2")], [D.diagram(("P-1", "cold water", ["3", "2"], []), ("P-9", "hot water", ["3", "2"], []))]])
    docs = build(rows=rows, sheets=sheets)
    if asked(docs):
        ids = [c["id"] for c in next(iter(asked(docs).values()))["choices"]]
        docs = build(answer(docs, r.choice(["yes", "not_sure", r.sample(ids, r.randint(1, len(ids)))])), rows=rows, sheets=sheets)
    for f, tag, x in tags:
        d, at = docs[f], (x * T.PPI, 160 * T.PPI)
        near = lambda p: p and abs(p[0] - at[0]) < 8 * T.PPI and abs(p[1] - at[1]) < 8 * T.PPI                          # noqa: E731
        assert any(near(s["at_pt"]) for s in d["sleeves"]) or any(near(n["at_pt"]) for n in DP.rows_of(d)) or any(near(n.get("at_pt")) or near(n.get("at_sheet_pt")) for n in d["not_placed"]) \
            or any(near(q.get("at_pt")) for q in d["questions"]), (f, tag, x)
