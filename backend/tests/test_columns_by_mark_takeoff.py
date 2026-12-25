"""What a person reads of the concrete columns: the takeoff, its lists and the 3D model, for any set. Invented sheets only."""
from __future__ import annotations

import random
import re

import pytest

fitz = pytest.importorskip("fitz")

from tests import test_columns_by_mark as G  # noqa: E402
from tests import test_columns_by_mark_ledger as L  # noqa: E402
from tests import test_columns_by_mark_wiring as W  # noqa: E402
from tests import test_plan_model3d as M3  # noqa: E402
from lib import plan_column_certificate as CERT  # noqa: E402
from lib import plan_columns_by_mark as CM  # noqa: E402
from lib import plan_model3d as M  # noqa: E402
from lib import plan_structural as S  # noqa: E402
from lib import plan_takeoff_export as TX  # noqa: E402
from lib import plan_takeoff_plain as PL  # noqa: E402
from lib import plan_takeoff_trades as T  # noqa: E402
from lib.plan_page import open_page  # noqa: E402

REG = {"usable": True, "margin": 3.0, "anchor_fraction": 0.9, "anchors": 40, "best_peak_anchors": 40, "second_peak_anchors": 10}


def floor(count, sheet="S-102", named=(), lost=None, **more):
    """A stored floor. Its certificate is whole but for `lost`, {proof: reason}; something open loses "nothing left out"."""
    lost = dict({CERT.NOTHING_LEFT_OUT: "1 outline not counted"} if any(n.get("open") for n in named) else {}, **(lost or {}))
    return dict({"count": count, "sheet": sheet, "by_size": {"12X24": count} if count else {}, "named": list(named),
                 "certificate": [CERT.proof(p, p not in lost, lost.get(p, "seen")) for p in CERT.PROOFS]}, **more)


def track(floors=None, **more):
    return dict({"record_type": "structure_track", "track": "filed", "columns_by_mark": dict(
        {"schedule_sheets": ["S-301"], "schedule_levels": {lv: ["C1"] for lv in floors or {}}, "floors": floors or {}}, **more)})


def member(level, element="column", sheet="S-109", drawn_as="at_level", n=1, **attrs):
    return [{"record_type": "structure", "track": "filed", "level": level, "element": element, "tag": None, "placement": "placed",
             "attrs": dict({"material": "concrete", "system": "concrete_column", "drawn_as": drawn_as}, **attrs), "evidence": {},
             "s_sheet": {"sheet_number": sheet}, "registration": dict(REG), "label": element}] * n


def read(*rows):
    tk = TX.Takeoff([], [], T.build(structure_rows=list(rows)), None)
    p = PL.plain(tk)
    TX.write(tk)                                                             # the workbook is made of the same rows
    return p, {r.what: r for r in p.rows}, re.sub(r"<[^>]+>", " ", PL.html(p))


def the_number(p):
    return next(r for r in p.rows if r.what.startswith("All concrete columns"))


# ── a floor belongs to one reader ─────────────────────────────────────────

@pytest.mark.parametrize("count", [0, None])
def test_a_floor_the_mark_reader_looked_at_is_its_alone(count):
    why = [{"kind": "two_plans", "mark": None, "at": None, "open": True, "why": "not counted: more than one plan"}]
    p, _rows, _page = read(track({"FLOOR_2": floor(count, named=why if count is None else ()), "FLOOR_3": floor(5, "S-103")}),
                           *member("FLOOR_2", sheet="S-102", n=20))
    r = the_number(p)
    assert r.qty == 5 and r.minimum is (count is None)
    assert not any("outlines" in x.what for x in p.rows)


@pytest.mark.parametrize("schedule", ["read", "none", "unread"])
def test_columns_counted_from_outlines_are_at_least_with_the_floors_and_the_reason(schedule):
    rows = member("FLOOR_4", sheet="S-104", n=6) + member("FLOOR_4", sheet="S-104", drawn_as="below", n=3)
    t = {"read": track({"FLOOR_2": floor(4)}), "none": {"record_type": "structure_track", "track": "filed"},
         "unread": track(schedule_sheets=[], unread_schedules=[{"sheet": "S-400", "title": "COLUMN SCHEDULE"}])}[schedule]
    p, _rows, page = read(t, *rows)
    (r,) = [x for x in p.rows if "from outlines" in x.what]
    assert r.qty == 6 and r.minimum and not r.checked, "what is drawn broken is not on this floor"
    assert "4th floor" in r.minimum_why
    assert {"read": "not counted by mark", "none": "no column schedule was read", "unread": "S-400"}[schedule] in r.minimum_why
    if schedule == "unread":
        assert "Sheet S-400 is a column schedule and could not be read, so columns were not counted by mark" in page


def test_a_structural_plan_that_did_not_pair_makes_the_outline_count_at_least_and_is_named():
    t = dict(track(schedule_sheets=[]), refused=[{"sheet": "S-206", "reason": "no architectural plan is titled BULKHEAD"}])
    p, _rows, page = read(t, *member("FLOOR_1", sheet="S-200", n=9))
    assert "S-206" in next(r for r in p.rows if "from outlines" in r.what).minimum_why and "S-206: not counted" in page


@pytest.mark.parametrize("element", ["beam", "slab_opening", "shear_wall", "wall"])
def test_a_concrete_member_read_from_its_outline_is_said_and_never_a_quantity(element):
    p, rows, page = read(track({"FLOOR_2": floor(4)}), *member("FLOOR_2", element, n=22), *member("FLOOR_2", element, drawn_as="below"))
    assert set(rows) == {"Concrete columns 12x24", "All concrete columns (every size together)"}
    assert sum(element.replace("_", " ") in n.what for n in p.left_out()) == 1, "one line, not one for every outline"


# ── what the person is told ───────────────────────────────────────────────

def test_a_counted_column_in_question_is_never_listed_as_left_out():
    named = [{"kind": "size_contradiction", "mark": "C1", "at": [72, 144], "why": "contradiction: drawn 12x30 in, scheduled 12X24"},
             {"kind": "size_gap", "mark": "C2", "at": [1, 1], "why": "size not settled: the schedule says 'SEE PLAN', not a size"}]
    f = floor(5, named=named, by_size={"12X24": 3, "size to settle, drawn 12x30 in, schedule 12X24": 1, "size not settled": 1},
              architect={"differences": ["C3: S-102 shows 1, A-102 shows 0"], "s_sheet": "S-102", "a_sheet": "A-102"})
    p, _rows, page = read(track({"FLOOR_2": f}))
    assert not p.left_out() and PL.not_in_totals(p, "filed", "Structure") is None
    said = " | ".join(n.what for n in p.please_check())
    for want in ("Column C1", "which size is right?", "SEE PLAN", "Column C3", "1.0 in from the left, 2.0 in from the top"):
        assert want in said, want
    assert PL.CHECK_TITLE in page and the_number(p).qty == 5 and the_number(p).checked
    s = PL.summary(p)
    assert s["not_checked"] == 0 and not s["left_out"] and len(s["please_check"]) == len(p.please_check()) > 0
    assert s["checked"] == 2, "the size two columns may still belong to is at least; the sum of the rows is not one more thing counted"
    size = next(r for r in p.rows if r.what.startswith("Concrete columns 12x24"))
    assert size.minimum and "2 column(s) with a size to settle" in size.minimum_why and PL.floor_cells(size, ["2"])[0] == "at least 3"


@pytest.mark.parametrize("kind", ["bubble", "dashed", "mark_in_words", "scheduled_one_side_not_found", "number_not_taken_as_mark"])
def test_everything_named_reaches_the_person(kind):
    p, _rows, _page = read(track({"FLOOR_2": floor(3, named=[{"kind": kind, "mark": "C7", "at": [720, 360], "open": False, "why": "the word 'C7'"}])}))
    assert the_number(p).checked and any("C7" in n.what and "S-102" in n.what for n in p.settled()), "settled, so not among what is open"


@pytest.mark.parametrize("kind", ["shear_wall", "odd_outline", "bubble_or_column", "no_scale", "apart", "in_schedule_box"])
def test_what_unfinishes_a_floor_is_said_with_its_mark_size_and_place(kind):
    p, _rows, _page = read(track({"FLOOR_2": floor(3, named=[
        {"kind": kind, "mark": "C7", "at": [720, 360], "size": "16x36 in", "open": True, "why": "it may be a column"}])}))
    assert the_number(p).minimum
    assert any(all(w in n.what for w in ("C7", "16x36 in", "10.0 in from the left, 5.0 in from the top")) for n in p.may_be_more())


def test_the_sentences_hold_no_codes_and_the_cell_beside_the_number_is_short():
    many = [{"kind": "outline_other_size", "mark": None, "at": [72 * k, 72], "size": f"{9 + k}x20 in", "open": True, "why": "w"}
            for k in range(20)]
    p, _rows, page = read(track({"FLOOR_2": floor(3, named=many, lost={CERT.NOTHING_LEFT_OUT: "20 outlines not counted"}), "ELEVATOR_BULKHEAD": floor(0, "S-110")}))
    assert "FLOOR_" not in page and "unfinished" not in page and "ELEVATOR_" not in page
    assert len(the_number(p).minimum_why) < 90 and "20 outlines not counted" in the_number(p).minimum_why


def test_a_typical_plan_is_labelled_and_said_once():
    f = dict(left_out=[{"why": "seen twice", "size": "24x40 in", "n": 2, "at": [[72, 144], [144, 72]], "solid": False}], typical=["FLOOR_5", "FLOOR_6"])
    p, _rows, _page = read(track({"FLOOR_5": floor(7, "S-104", **f), "FLOOR_6": floor(7, "S-104", **f)}))
    assert the_number(p).qty == 14 and "one plan drawn for the 5th floor and 6th floor" in the_number(p).checked_text
    (line,) = p.settled()
    assert not p.left_out() and "5th floor and 6th floor" in line.what


def test_what_is_left_out_for_two_reasons_is_said_with_both_its_size_and_its_places():
    why = CERT.words(["size", "unfilled"])
    p, _rows, page = read(track({"FLOOR_2": floor(3, left_out=[{"why": why, "size": "24x40 in", "n": 2, "at": [[72, 144], [144, 72]], "solid": False}])}))
    assert the_number(p).checked
    for want in ("Columns, 2nd floor: 2 outlines", "24x40 in", why, "1.0 in from the left, 2.0 in from the top"):
        assert want in page, want


# ── a number without "at least" is earned ─────────────────────────────────

@pytest.mark.parametrize("proof", CERT.PROOFS)
@pytest.mark.parametrize("how", ["lost", "missing", "no evidence"])
def test_a_floor_with_any_proof_missing_is_at_least_everywhere_it_is_printed(proof, how):
    f = floor(3, lost={proof: "the reason of it"} if how == "lost" else None)
    if how == "missing":
        f["certificate"] = [p for p in f["certificate"] if p["proof"] != proof]
    if how == "no evidence":
        f["certificate"] = [dict(p, said="") if p["proof"] == proof else p for p in f["certificate"]]
    p, _rows, page = read(track({"FLOOR_2": f, "FLOOR_3": floor(5, "S-103")}))
    r = the_number(p)
    assert r.minimum and not r.checked and r.qty == 8 and "2nd floor" in r.minimum_why
    assert PL.floor_cells(r, ["2", "3"]) == ["at least 3", 5, PL.floor_cells(r, ["2", "3"])[-1]] and "at least 3" in page
    if how == "lost":
        assert "the reason of it" in r.minimum_why


def test_a_stored_floor_with_no_certificate_is_at_least():
    f = floor(3)
    del f["certificate"]
    assert the_number(read(track({"FLOOR_2": f}))[0]).minimum


@pytest.mark.parametrize("more", [{"schedule_levels": {"FLOOR_2": ["C1"], "FLOOR_4": ["C1", "C7"]}}, {"building_levels": ["FLOOR_2", "FLOOR_4"]}])
def test_a_floor_with_no_counted_plan_is_named_and_the_building_is_at_least(more):
    p, _rows, page = read(track({"FLOOR_2": floor(3)}, **more))
    r = the_number(p)
    assert r.minimum and "4th floor" in r.minimum_why and "no structural plan of it was counted" in page
    assert ("C7" in page) is ("schedule_levels" in more)
    assert PL.floor_cells(r, ["2", "4"])[:2] == [3, PL.NOT_COUNTED_CELL]


def test_a_building_is_whole_only_when_the_schedules_levels_are_known():
    assert the_number(read(track({"FLOOR_2": floor(3)}))[0]).checked
    assert the_number(read(track({"FLOOR_2": floor(3)}, schedule_levels={}))[0]).minimum


@pytest.mark.parametrize("f", [None, {}, {"count": 5}, {"count": 5, "by_size": {"12X24": 3}},
                               {"count": 5, "by_size": {"12X24": 5}, "named": [{}, None, {"open": True}, {"kind": "contradiction", "open": True}]},
                               {"count": None, "named": None, "by_size": None, "architect": None}])
def test_an_odd_stored_row_never_breaks_the_page_nor_loses_a_column(f):
    p, _rows, _page = read(track({"FLOOR_2": f, "FLOOR_3": floor(2, "S-103")}))
    assert the_number(p).qty == 2 + ((f or {}).get("count") or 0)


def test_a_failed_structure_step_is_said():
    _p, _rows, page = read({"record_type": "structure_unavailable", "project_id": "p", "error": "x"})
    assert "The structure was not checked" in page


# ── the structure step ────────────────────────────────────────────────────

def test_a_failing_column_reader_costs_the_columns_and_nothing_else(tmp_path, monkeypatch):
    made = G.make_set(3, tmp_path)

    def broken(*_a, **_k):
        raise RuntimeError("no")
    monkeypatch.setattr(CM, "read_set", broken)
    out = S.run_track(G.pages()[:2], lambda p: open_page(made["path"], p["page_number"]), track="filed")
    _p, _rows, page = read(S.track_row("filed", out, project_id="p", company_id="c"))
    assert "columns were not counted by mark" in page


def test_one_sheet_that_cannot_be_read_is_named_and_takes_no_other_with_it(tmp_path, monkeypatch):
    real = CM.read_plan

    def one_fails(page, *a, **k):
        if "3RD" in str(k.get("title")):
            raise ValueError("no")
        return real(page, *a, **k)
    monkeypatch.setattr(CM, "read_plan", one_fails)
    rng = random.Random(1)
    res = L.build(tmp_path, [("S-102", "2ND FLOOR FRAMING PLAN", L.four(rng)), ("S-103", "3RD FLOOR FRAMING PLAN", L.four(rng))])
    assert res["floors"]["FLOOR_2"]["count"] == 4 and res["floors"]["FLOOR_3"]["count"] is None
    assert any("S-103" in r.reason for r in L.takeoff(res).refused)


def test_borrowed_columns_are_labelled_even_when_nothing_pairs(tmp_path):
    made = G.make_set(3, tmp_path)
    out = S.run_track(G.pages()[:2], lambda p: open_page(made["path"], p["page_number"]), track="post_co", borrowed_from="filed")
    p, _rows, _page = read(S.track_row("post_co", out, project_id="p", company_id="c"))
    assert p.rows and all("from the city-filed drawings" in r.what for r in p.rows)


def test_an_unreadable_column_schedule_is_named_by_its_sheet(tmp_path):
    doc = fitz.open()
    G.Sheet(doc, 0, False).text(300, 300, "COLUMN SCHEDULE", size=14)
    plan = G.Sheet(doc, 0, False)
    L.four(random.Random(1))(plan)
    path = str(tmp_path / "u.pdf")
    doc.save(path)
    res = CM.read_set(G.pages()[:2], lambda p: open_page(path, p["page_number"]))
    assert [u["sheet"] for u in res["unread_schedules"]] == ["S-301"]
    _p, _rows, page = read({"record_type": "structure_track", "track": "filed", "columns_by_mark": CM.report(res)})
    assert "Sheet S-301 is a column schedule and could not be read" in page


# ── any words on a sheet ──────────────────────────────────────────────────

WORDS = ["C1", "C2", "C1 & C2", "1/2", "3/4", "1,2", "12X24", "2ND FLOOR", "ROOF", "SEE PLAN", '"', "DO", "-", "&", "/", "C1/C2", "UP TO",
         "COLUMN SCHEDULE", "MARK", "#6", '24" DIA', "Ø", "N.T.S.", '3/16" = 1\'-0"', "S-301", "FLOOR", "4TH", "", " ", "12X", "X24", "0X0"]


@pytest.mark.parametrize("seed", range(12))
def test_no_words_on_a_sheet_break_the_reader(tmp_path, seed):
    rng = random.Random(seed)

    def scatter(sh):
        for _ in range(rng.randint(1, 40)):
            t = rng.choice(WORDS) if rng.random() < 0.8 else "".join(rng.choice("C12X&/,.'\"-# ") for _ in range(rng.randint(1, 6)))
            if t.strip():
                sh.text(rng.choice([95, 181, 243, 400, 700]), rng.choice([60, 116, 159, 217, 600, 900]), t, size=rng.choice([7, 8, 9, 12]))
    res = L.build(tmp_path, [("S-102", "2ND FLOOR FRAMING PLAN", L.four(rng)), ("S-501", "TYPICAL DETAILS", scatter)],
                  extra_schedule=scatter if seed % 2 else None)
    assert res is not None
    read({"record_type": "structure_track", "track": "filed", "columns_by_mark": CM.report(res)})
    if not seed % 2:
        assert res["floors"]["FLOOR_2"]["count"] == 4


@pytest.mark.parametrize("words", ["C1 & C2", "1/2", "3/4", "1,2"])
def test_a_short_line_beside_a_size_does_not_break_the_schedule_search(tmp_path, words):
    def detail(sh):
        for x, y, t in ((300, 300, "TYPICAL COLUMN DETAIL"), (500, 600, "12X24"), (500, 700, "14X24"), (200, 650, "2ND FLOOR"), (520, 500, words)):
            sh.text(x, y, t)
    res = L.build(tmp_path, [("S-102", "2ND FLOOR FRAMING PLAN", L.four(random.Random(1))), ("S-501", "TYPICAL DETAILS", detail)])
    assert res["floors"]["FLOOR_2"]["count"] == 4


# ── sheets ────────────────────────────────────────────────────────────────

def test_a_plot_plan_with_no_column_is_no_missing_floor(tmp_path):
    res = L.build(tmp_path, [("S-102", "2ND FLOOR FRAMING PLAN", L.four(random.Random(1))),
                             ("S-001", "PLOT PLAN AND NOTES", lambda sh: sh.text(300, 300, "GENERAL NOTES"))])
    got = L.takeoff(res)
    assert L.whole(got, "2nd floor") and not any("S-001" in str(x) for x in (*got.totals, *got.refused))


def test_a_bulkhead_and_an_elevator_bulkhead_are_two_levels(tmp_path):
    rng = random.Random(2)
    res = L.build(tmp_path, [("S-109", "BULKHEAD FRAMING PLAN", L.four(rng)), ("S-110", "ELEVATOR BULKHEAD FRAMING PLAN", L.four(rng))])
    assert {lv: f["sheet"] for lv, f in res["floors"].items()} == {"BULKHEAD": "S-109", "ELEVATOR_BULKHEAD": "S-110"}
    assert not any(n["kind"] == "two_plans" for f in res["floors"].values() for n in f["named"])


def test_a_grey_fill_with_its_lines_drawn_apart_is_a_filled_outline(tmp_path):
    rng = random.Random(3)

    def draw(sh):
        L.four(rng)(sh)
        x0, y0, x1, y1 = G.outline(sh, 500, 600, (12, 24), False)
        q = sh.page.new_shape()
        q.draw_rect(fitz.Rect(sh._p(x0, y0), sh._p(x1, y1)))
        q.finish(color=None, fill=(0.8, 0.8, 0.8))
        q.commit()
        for a, b in (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))):
            sh.line(a, b, width=0.84)
    assert L.open_kinds(L.build(tmp_path, [("S-102", "2ND FLOOR FRAMING PLAN", draw)])) == {"outline_without_mark": 1}


def test_specks_that_end_short_of_a_small_columns_edge_are_still_named(tmp_path):
    rng = random.Random(5)
    big = {m: {f: (24, 36) for f in range(4)} for m in L.M}

    def draw(sh):
        L.four(rng, size=(24, 36))(sh)
        x0, y0, x1, y1 = G.outline(sh, 500, 650, (12, 24), False)            # the wall it stands in closes its fourth side
        for a, b in (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1))):
            sh.line(a, b, width=0.84)
        for i in range(16):
            sh.line((x0 + 2 + (x1 - x0 - 4) * (i % 4) / 3, y0 + 4 + (y1 - y0 - 8) * (i // 4) / 3), (x0 + 2.6 + (x1 - x0 - 4) * (i % 4) / 3,
                    y0 + 4.5 + (y1 - y0 - 8) * (i // 4) / 3), width=0.1)
    res = L.build(tmp_path, [("S-102", "2ND FLOOR FRAMING PLAN", draw)], cells=big)
    assert res["floors"]["FLOOR_2"]["count"] == 4 and sum(L.open_kinds(res).values()) == 1, res["floors"]["FLOOR_2"]["left_out"]


def test_the_corners_round_a_section_bubble_are_no_columns(tmp_path):
    def draw(sh):
        L.four(random.Random(4))(sh)
        x, y, r = 700, 700, 18
        sh.circle(x, y, r)
        sh.line((x - r, y), (x + r, y))
        sh.text(x, y - 8, "4", size=7)
        sh.text(x, y + 8, "S-301", size=7)
        q = sh.page.new_shape()                                              # what is left of a triangle outside the circle
        for sx in (-1, 1):
            q.draw_polyline([sh._p(x + sx * a, y - b) for a, b in ((r, 0), (1.42 * r, 0), (0.72 * r, 0.72 * r), (0.95 * r, 0.32 * r), (r, 0))])
        q.finish(color=None, fill=(0, 0, 0), closePath=False)
        q.commit()
    res = L.build(tmp_path, [("S-102", "2ND FLOOR FRAMING PLAN", draw)])
    assert not L.open_kinds(res), res["floors"]["FLOOR_2"]["named"]


# ── the 3D model ──────────────────────────────────────────────────────────

@pytest.mark.parametrize("shift, both", [(0.0, 1), (3.0, 1), (60.0, 2)])
def test_a_column_on_the_structural_and_the_architects_plan_is_drawn_once(shift, both):
    walls, st, k, a = M3.rows("filed")
    box = (100.0 + shift, 100.0, 118.0 + shift, 136.0)
    wall = M3.wall(77, "FLOOR_2", box, typ=None)
    walls.append(wall)
    row = W._column_row()
    row["record_type"] = "structure"
    m = M.build_track("filed", wall_rows=walls, structure_rows=st + [row], stack_rows=k, area_rows=a, level_record=M3.LEVELS,
                      registrations=M3.REGS,
                      door_rows=[{"record_type": M.RECORD_DOORS, "track": "filed", "page_id": wall["page_id"], "columns": [list(box)]}])
    cols = [e for e in m["elements"] if e["kind"] == "column"]
    assert len(cols) == both == m["counts"]["column"]
    if both == 1:
        assert cols[0]["tag"] == "C1" and "also drawn on" in str(cols[0])
        assert any("same column as the structural plan's" in str(r) for r in m["refused_detail"])
