"""A floor's line says what WAS checked and names its own gaps; what is never checked anywhere stands once; reasons are plain."""
from __future__ import annotations

from unittest import mock

import pytest

from lib import plan_clash as C
from lib import plan_clash_concrete as X
from lib import plan_clash_floors as F

A3 = {"page_id": "a3", "sheet_number": "A-103", "sheet_title": "THIRD FLOOR PLAN"}
UNIVERSAL = ["beam depth and pipe height are not drawn: a run across a beam is flagged by its plan position only",
             "ducts and sprinklers are not checked: they are on their own drawings, which are not read here", "rebar is not read"]
GAPS = {"S-202: printed beam and wall marks were not cross-checked on this sheet": "Beam and wall marks not cross-checked",
        "no sleeve sheet is placed for this floor: sleeves are not checked, and no riser is compared with a sleeve": "Sleeves not checked",
        "no beam is placed on this plan: pipes through beams are not checked": "Pipes through beams not checked",
        "no design riser is placed on this plan: risers are not checked": "Risers not checked",
        "no horizontal pipe is placed on this plan: runs are not checked": "Pipe runs not checked",
        "ceiling pipes hang under the slab above: the beams of the floor above, and how deep they are, are not checked against them":
            "Ceiling pipes not checked against the beams above",
        "S-202: 2 note symbols, not checked as concrete": "2 note symbols not checked as concrete",
        "a line nobody has seen before": "A line nobody has seen before"}


# the pipes of floor 3 stand in their sleeves: the line-up is proven (what an unproven one says is pinned elsewhere)
PROVEN = [{"difference": "summary", "track": "t", "floor": "3", "counts": {"risers": 4, "matched": 4},
           "line_up": {"on_a_hole": 4, "elsewhere": 0, "proven": True}}]


def floor(gaps=(), **counts):
    n = dict({"risers": 4, "sleeves": 9, "columns": 3, "shear_walls": 2, "beams": 1}, **counts)
    cov = {"track": "t", "level": "FLOOR_3", "floor": "3", "counts": n, "checked": [], "not_checked": list(gaps) + UNIVERSAL}
    pipe = {"record_type": "stack", "track": "t", "a_sheet": A3, "footprint_arch": {"x": 1}}
    (row,) = F.floor_statuses(structure=[], plumbing=[pipe], sleeves=[], sleeve_sheets=[], pages=[], coverage=[cov],
                              not_checked=[], reads=[], pair_refusals=[], inconsistencies=PROVEN)
    return row


def test_a_floor_says_what_was_checked():
    row = floor()
    assert row["status"] == F.FULL
    assert row["text"] == "Floor 3: pipes, sleeves and openings checked against columns, walls and beams."
    assert floor(sleeves=0, beams=0)["text"] == "Floor 3: pipes checked against columns and walls."


@pytest.mark.parametrize("line,words", GAPS.items())
def test_a_floor_with_a_gap_of_its_own_never_reads_as_complete(line, words):
    row = floor([line])
    assert row["status"] == F.PARTIAL and words in row["text"] and "in full" not in row["text"]
    assert "\n" not in row["text"] and "S-202:" not in row["text"]


def test_every_gap_is_named_on_the_one_line():
    row = floor(list(GAPS))
    assert all(w in row["text"] for w in GAPS.values())


def payload(rows):
    summ = {"record_type": "clash_summary", "emit_version": C.EMIT_VERSION, "computed_at": "2026-12-23T00:00:00+00:00", "summary": {}}
    return C.route_payload(list(rows) + [summ])


def cov(level, extra=()):
    return {"record_type": "clash_coverage", "emit_version": C.EMIT_VERSION, "track": "t", "level": level, "floor": level[-1],
            "typical_floors": [], "a_sheet": A3, "checked": ["x"], "not_checked": list(extra) + UNIVERSAL, "counts": {"sleeves": 3}}


def test_what_is_never_checked_stands_once():
    row = floor()
    pay = payload([row, cov("FLOOR_2"), cov("FLOOR_3", ["a gap"])])
    assert pay["never_checked"] == ("Not part of this check: ducts (other than openings on the sleeve drawing), sprinklers, "
                                    "rebar, pipe heights.")
    lines = [l for c in pay["coverage"] for l in c["not_checked"]] + pay["coverage_common"]
    assert lines == ["a gap"]
    assert not [n for n in pay["not_checked"] if n["what"] in ("Reinforcing steel", "Ducts", "Heights")]


def refused(what, label, why, level=None):
    return {"record_type": "clash_not_checked", "what": what, "label": label, "reason": why, "track": "t", "level": level}


def test_the_reason_comes_first_in_plain_words():
    got = X.plain_not_checked([
        {"what": "sleeve sheet ROOF SLEEVES", "why": "the sleeve sheet is not read: 0 architectural plans are titled for floor roof", "level": "ROOF"},
        {"what": "sleeve sheet 3RD SLEEVES", "why": "the sleeve sheet is not read: the sheet could not be read (ValueError: x)", "level": "FLOOR_3"},
        {"what": "structure pair S-206.00", "why": "the structural sheet is not paired with an architect plan: no architectural plan "
                                                   "in this track is titled BULKHEAD (S-206.00 'BULKHEAD FRAMING PLAN')"},
        {"what": "the roof", "why": "x"}])
    assert [g["line"] for g in got] == [
        "The roof's sleeve drawing doesn't match a floor plan, so its holes were not compared.",
        "Floor 3's sleeve drawing could not be read, so its holes were not compared.",
        "Structural drawing S-206 was not compared: no architect's floor plan is titled bulkhead.",
        "The roof is checked only where this list says so, floor by floor."]


def test_drawings_that_disagree_say_why_in_plain_words():
    def diff(floor_, none):
        return {"record_type": "clash_inconsistency", "emit_version": C.EMIT_VERSION, "concrete": True, "difference": "summary", "kind": "riser_sleeve_difference",
                "track": "t", "floor": floor_, "level": f"FLOOR_{floor_}",
                "counts": {"risers": 30, "none_within_30": none, "matched": 30 - none}}
    short = {"record_type": "clash_inconsistency", "emit_version": C.EMIT_VERSION, "concrete": True, "track": "t",
             "kind": "structure_difference", "level": "FLOOR_2", "element": "column", "drawn_on": "structural sheet",
             "a_sheet": A3, "flag_id": "c", "floors": ["2", "3", "4", "4"], "detail": "d",
             "message": "column drawn on the structural sheet only 80% covered by the sleeve sheet (floors 2 to 4)"}
    lines = {l["id"]: l["plain"] for l in payload([diff("2", 20), diff("3", 28), short])["inconsistencies"]}
    assert lines["riser-sleeve-summary"] == "48 pipes on floors 2 and 3 have no sleeve near them on the sleeve drawing."
    assert lines["c"] == "A column on the structural plan is only partly on the sleeve drawing (floors 2 to 4)."


# ── the sleeve sheets' plan, by the same rule as plumbing and structural ────

def sleeves(arch, drawings, floor_title="ROOF FLOOR SLEEVES"):
    from lib import plan_sleeves as SL
    from lib import plan_sheet_kind as K
    pages = arch + [{"page_id": "sl", "sheet_number": "S-210", "sheet_title": floor_title}]
    seen = []

    class Pg:
        words, drawings, directed_word_boxes = [], [], []
        width, height, rotation, path, page_number = 100, 100, 0, "x", 1
        def close(self): pass
    reg = {"usable": True, "independently_confirmed": True}
    with mock.patch.object(SL, "candidate_pages", lambda ps: [ps[-1]]), mock.patch.object(SL, "is_sleeve_sheet", lambda *a: (True, None)), \
            mock.patch.object(SL, "read_sheet", lambda pg: {"sleeves": [], "legend": {"entries": {}}, "skipped": {}, "refused": None}), \
            mock.patch.object(SL, "page_scale", lambda pg: (9.0, "x")), mock.patch.object(SL, "symbol_scale", lambda r: {}), \
            mock.patch.object(SL, "_try_registrations", lambda a, *r: seen.append(a) or (1.0, reg)), \
            mock.patch.object(SL, "sleeve_rows", lambda *a, **k: []), mock.patch.object(SL, "read_redraw", lambda pg, limits=None: {"columns": [], "walls": []}), \
            mock.patch.object(SL, "redraw_rows", lambda *a, **k: []), mock.patch("lib.plan_sheet.load_sheet", lambda pg: pg), mock.patch("lib.plan_align.describe", lambda *a: None), \
            mock.patch.object(K, "drawings_reader", lambda op: (lambda p: drawings)):
        out = SL.read_sleeve_sheets([("t", pages)], lambda p: Pg())
    return out["sheets"][0], seen


def plan(n, t):
    return {"page_id": n, "sheet_number": n, "sheet_title": t}


COMPOUND = plan("A-105", "ROOF AND BULKHEAD PLAN")


def test_a_compound_plan_serves_the_sleeves_of_a_level_with_no_plan_of_its_own():
    row, _ = sleeves([COMPOUND], [()])
    assert row["status"] == "read" and row["a_sheet"]["sheet_number"] == "A-105"
    row, _ = sleeves([plan("A-104", "ROOF PLAN"), COMPOUND], [()])
    assert row["status"] == "read" and row["a_sheet"]["sheet_number"] == "A-104"


def test_two_drawings_and_no_caption_refuse_the_sleeves_with_the_reason():
    row, _ = sleeves([COMPOUND], [(), ()])
    assert row["status"] == "refused" and "2 drawings" in row["reason"] and "caption" in row["reason"]


def test_two_drawings_line_the_sleeves_up_on_the_captioned_one_alone():
    from lib.plan_sheet_kind import Drawing
    from lib.plan_sheet_roles import MaskedPage
    a, b = Drawing(("ROOF",)), Drawing(("BULKHEAD",))
    a.bbox, b.bbox = (0, 0, 10, 10), (20, 0, 30, 10)
    row, seen = sleeves([COMPOUND], [a, b])
    assert row["status"] == "read" and isinstance(seen[0], MaskedPage)


def test_a_sleeve_drawing_that_was_not_used_is_said_once():
    cov = {"track": "t", "level": "ROOF", "floor": "roof", "counts": {"risers": 4, "columns": 3}, "checked": [],
           "not_checked": ["no sleeve sheet is placed for this floor: sleeves are not checked, and no riser is compared with a sleeve"]}
    pipe = {"record_type": "stack", "track": "t", "a_sheet": {"sheet_title": "ROOF PLAN"}, "footprint_arch": {"x": 1}}
    (row,) = F.floor_statuses(structure=[], plumbing=[pipe], sleeves=[], pages=[], coverage=[cov], not_checked=[], reads=[],
                              pair_refusals=[], sleeve_sheets=[{"track": "t", "floor": "roof", "status": "refused"}],
                              inconsistencies=[dict(PROVEN[0], floor="roof")])
    assert row["text"] == "Roof: pipes checked against columns. Sleeves not checked: the sleeve drawing for this floor could not be used."


# ── the one line under the headline, and equal floors said once ─────────────

MARKS = "Beam and wall marks not cross-checked"


def frow(fl, gaps=(), status=None, done="pipes checked against columns and walls", track="t"):
    gaps = list(gaps)
    status = status or (F.PARTIAL if gaps else F.FULL)
    return {"record_type": "clash_floor", "track": track, "floor": fl, "level": fl, "status": status, "reasons": [],
            "done": None if status == F.NOT_CHECKED else done, "gaps": gaps, "text": "x"}


def baily():
    return [frow("1", [MARKS, "2 hatchings not checked"])] + [frow(str(n), [MARKS]) for n in range(2, 8)] \
        + [frow("roof", [MARKS, "Sleeves not checked: the sleeve drawing for this floor could not be used"])]


def test_one_line_says_which_floors_and_what_every_floor_lacks():
    got = F.summarise(baily(), "ducts, sprinklers, rebar, pipe heights")
    assert got["line"] == ("Pipes compared with columns and walls: floors 2 to 7. Pipes compared with columns and walls in part: floor 1 and the roof. "
                           "Not part of this check: ducts, sprinklers, rebar, pipe heights. On every floor: beam and wall marks not cross-checked.")


def test_equal_floors_are_one_line_and_a_shared_gap_is_not_repeated():
    got = F.summarise(baily(), "ducts")["groups"]
    assert [g["text"] for g in got] == [
        "Floor 1: pipes checked against columns and walls. 2 hatchings not checked.",
        "Floors 2 to 7: pipes checked against columns and walls.",
        "Roof: pipes checked against columns and walls. Sleeves not checked: the sleeve drawing for this floor could not be used."]


def test_a_floor_not_checked_is_named_and_never_counted_as_checked():
    rows = [frow("1"), frow("2"), dict(frow("3", status=F.NOT_CHECKED), reasons=["no structural plan for this floor"])]
    got = F.summarise(rows, "ducts")
    assert got["line"] == "Pipes compared with columns and walls: floors 1 and 2. Pipes not compared with columns and walls: floor 3. Not part of this check: ducts."
    assert got["groups"][-1] == {"status": F.NOT_CHECKED, "text": "Floor 3: pipes NOT CHECKED against columns and walls. No structural plan for this floor."}


def test_one_floor_alone_shares_nothing():
    assert F.summarise([frow("1", [MARKS])], "ducts")["line"] == "Pipes compared with columns and walls in part: floor 1. Not part of this check: ducts."


@pytest.mark.parametrize("seed", range(60))
def test_every_floor_is_in_exactly_one_list_and_a_gap_of_its_own_is_in_part(seed):
    import random
    import re
    r = random.Random(seed)
    rows = [frow(str(n), r.sample([MARKS, "a", "b"], r.randint(0, 2)), F.NOT_CHECKED if r.random() < .15 else None)
            for n in range(1, r.randint(2, 7))]
    got = F.summarise(rows, "ducts")
    seen = [x for x in rows if x["status"] != F.NOT_CHECKED]
    shared = set.intersection(*[set(x["gaps"]) for x in seen]) if len(seen) > 1 else set()

    def named(head):
        m = re.search(head + r": (floors? [\d, to and]+)", got["line"])
        if not m:
            return set()
        t = m.group(1)
        spans = re.findall(r"(\d+) to (\d+)", t)               # "floors 1 to 3 and 5"
        return set(re.findall(r"\d+", t)) | {str(n) for lo, hi in spans for n in range(int(lo), int(hi) + 1)}
    for x in rows:
        head = "Pipes not compared with columns and walls" if x["status"] == F.NOT_CHECKED else ("Pipes compared with columns and walls in part" if set(x["gaps"]) - shared else "Pipes compared with columns and walls")
        assert x["floor"] in named(head), (got["line"], x)
    assert len(got["groups"]) <= len(rows)


def test_the_payload_carries_the_summary_and_drops_the_roof_row_its_floor_line_covers():
    rows = [dict(frow("1"), emit_version=C.EMIT_VERSION), dict(frow("roof", ["Sleeves not checked: x"]), emit_version=C.EMIT_VERSION),
            refused("the roof", "", "standing")]
    summ = {"record_type": "clash_summary", "emit_version": C.EMIT_VERSION, "computed_at": "2026-12-23T00:00:00+00:00",
            "summary": {}, "limits": [{"what": "the roof", "why": "x"}]}
    pay = C.route_payload(rows + [summ])
    assert pay["floor_summary"][0]["line"].startswith("Pipes compared with columns and walls: floor 1. Pipes compared with columns and walls in part: the roof.")
    assert [g["track"] for g in pay["floor_groups"]] == ["t", "t"]
    pay = C._drop_said_twice(dict(pay, not_checked=[{"what": "The roof"}, {"what": "Ducts"}, {"what": "other"}]))
    assert [n["what"] for n in pay["not_checked"]] == ["other"]
