"""WHAT A REVIEW OF THE SLEEVE DRAWING FOUND, each as one general rule on made-up readings: no hole that no drawing shows, no pipe that vanishes without a word, and no
sheet that says more than was looked at."""
from __future__ import annotations

import io
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import plan_grid_lines as G  # noqa: E402
from lib import plan_sleeve_compare as C  # noqa: E402
from lib import plan_sleeve_dxf as D  # noqa: E402
from lib import plan_sleeve_places as P  # noqa: E402
from lib import plan_sleeve_sheet as H  # noqa: E402
from lib import plan_sleeve_sizes as Z  # noqa: E402
from lib import plan_sleeve_store as W  # noqa: E402
from lib import plan_sleeve_xlsx as X  # noqa: E402
from test_sleeve_shop_drawing_places import GRID, PPI, arch, base, build, columns, ends, member, riser, tags, why  # noqa: E402

META = {"project": "Demo job", "date": "December 24, 2026"}


def words(doc, **k):
    """Everything the sheets of a floor say, as one text."""
    got = H.sheets(H.in_plain_words(doc), {}, dict(META, **k))
    import pypdfium2 as pdfium
    f = pdfium.PdfDocument(H.write(got["pages"], "t", H.DRAFT))
    try:
        return " ".join(" ".join(p.get_textpage().get_text_range().split()) for p in f)
    finally:
        f.close()


def cells(doc):
    buf = io.BytesIO()
    X.workbook([doc], META).save(buf)
    from openpyxl import load_workbook
    return load_workbook(io.BytesIO(buf.getvalue()))


# ── nothing a plan draws goes missing in silence ───────────────────────────

def test_a_pipe_mark_the_reader_could_not_name_is_listed_with_its_place():
    left = [{"x": 150.0, "y": 90.0, "r": 3.0, "why": "the app could not read a name or follow a round tag there"}]
    rows = [riser("2", "S-1", "sanitary", 100, 100, '4" UP&DN'),
            base("2", record_type="pipe_symbols", symbols=[], unread=left, unproven=[dict(left[0], x=300.0)], labels_alone=[{"text": "FD", "x": 200.0, "y": 90.0, "why": "its line ends on no drain"}],
                 other_round=7, tags_lost=[])]
    d = build(rows)["2"]
    at = {tuple(n["at_sheet_pt"]): n["reason"] for n in d["not_placed"] if n["at_sheet_pt"]}
    assert {(150.0, 90.0), (300.0, 90.0), (200.0, 90.0)} <= set(at) and "name" in at[(150.0, 90.0)]
    assert any("7 " in n and "round" in n for n in d["notes"])


def test_marks_of_a_plan_laid_on_another_architects_sheet_are_listed():
    other = dict(arch("2"), page_id="A2b", sheet_number="A-102b")
    rows = [riser("2", "S-1", "sanitary", 100, 100, '4" UP&DN'), dict(riser("2", "V-7", "vent", 200, 100, '3" UP&DN'), a_sheet=other, plumbing_sheet="P-202", plumbing_page_id="P-202")]
    d = build(rows)["2"]
    assert tags(d) == ["S-1"] and "another" in why(d, "V-7")


def test_when_this_floors_plan_was_not_used_a_pipe_from_below_is_not_said_to_turn():
    bad = dict(riser("2", "S-1", "sanitary", 100, 100, '4" UP&DN'), placement_refused="the walls of the two sheets do not agree", at_arch=None)
    d = build([riser("1", "S-1", "sanitary", 100, 100, '4" UP'), bad])["2"]
    below = [n["reason"] for n in d["not_placed"] if n["sheet"] == "P-101"]
    assert below and all("P-102 was not used" in r for r in below) and not any("nothing of its kind" in r for r in below)


def test_a_reading_without_the_pass_for_untagged_marks_says_so():
    d = build([riser("2", "S-1", "sanitary", 100, 100, '4" UP&DN')])["2"]
    assert any("without a tag" in n and "P-102" in n for n in d["notes"])


# ── no hole that no drawing shows ──────────────────────────────────────────

def _aside(f, tag, xs, note='1" UP&DN', **k):
    return [riser(f, tag, "hot water", x, 100, note, tag_at=(500.0, 300.0), **k) for x in xs]


def test_a_riser_that_steps_aside_one_floor_down_makes_one_hole_up_here():
    """Floor 2 comes up at 200 and goes on at 214; floor 3 draws both places again. Only 214 is a hole in slab 3."""
    d = build([riser("1", "W-1", "hot water", 200, 100, '1" UP'), *_aside("2", "W-1", (200, 214)), *_aside("3", "W-1", (214, 200))])
    assert [round(s["at_pt"][0] / PPI) for s in d["2"]["sleeves"]] == [200]
    assert [round(s["at_pt"][0] / PPI) for s in d["3"]["sleeves"]] == [214]
    assert "steps aside" in why(d["3"], "W-1")


def test_a_mark_that_is_also_drawn_without_its_tag_is_still_one_of_the_two():
    d = build([riser("1", "S-2", "hot water", 200, 100, '1" UP'), *_aside("2", "S-2", (200, 264)), ends("2", (264, 100, "hot water", {}))])["2"]
    assert [round(s["at_pt"][0] / PPI) for s in d["sleeves"]] == [200]


def test_two_marks_under_one_tag_that_both_stand_over_pipes_are_not_both_sure():
    d = build([*_aside("1", "W-1", (200, 214), '1" UP'), *_aside("2", "W-1", (200, 214))])["2"]
    assert all(any("one tag" in c for c in s["doubt"]) for s in d["sleeves"])
    assert not d["sleeves"] or "TO CONFIRM" in words(d)


def test_a_riser_that_only_starts_here_is_not_given_the_hole_of_another_riser_below():
    d = build([riser("1", "CW-2", "cold water", 200, 100, '1" UP'), riser("2", "W-2", "cold water", 203, 100, '2" UP')])["2"]
    assert not d["sleeves"] and any("CW-2" in q["why"] for q in d["questions"])


def test_two_names_for_one_pipe_are_said_and_two_sizes_are_to_confirm():
    s, = build([riser("1", "CW-2", "cold water", 200, 100, '1" UP'), riser("2", "W-2", "cold water", 200, 100, '3/4" DHW UP&DN')])["2"]["sleeves"]
    assert any("CW-2" in c for c in s["doubt"]) and s["pipe_size"]["status"] == "to_confirm"


def test_a_tag_that_says_another_service_than_the_pipes_layer_is_said_on_the_sheet_and_in_the_list():
    r = dict(riser("2", "V-19", "vent", 100, 100, '4" UP&DN'), pipe_systems=["sanitary"])
    d = build([r])["2"]
    s, = d["sleeves"]
    assert any("V-19" in c and "vent" in c for c in s["doubt"]) and "its tag" not in s["service_basis"].replace("its tag says", "")
    said = words(d)
    assert "TO CONFIRM" in said and "tag says vent" in said
    assert any("vent" in str(c.value) and "tag says" in str(c.value) for row in cells(d)["Plumbing sleeves"].iter_rows() for c in row if c.value)


def test_a_drain_that_stands_outside_the_building_is_asked_not_drawn():
    rows = [ends("1", (-170, 130, "drain", {"kind": "drain", "through": True}), (120, 130, "drain", {"kind": "drain", "through": True}))]
    d = build(rows, floors="1")["1"]
    assert [round(s["at_pt"][0] / PPI) for s in d["sleeves"]] == [120] and any("outside" in n["reason"] for n in d["not_placed"])


# ── which way a note says ──────────────────────────────────────────────────

@pytest.mark.parametrize("line,ways", [('4" UP, 4" DN', ("up", "down")), ('UP/4" DN', ("up", "down")), ('4" UP. & DN.', ("up", "down")), ("UP TO ROOF & DN TO CELLAR", ("up", "down")),
                                       ('4" UP FROM BELOW', ("down",)), ('4" DN FROM ABOVE', ("up",)), ('4" UP TO ROOF', ("up",)), ('4" UP.', ("up",)), ('4" DN TO CELLAR', ("down",))])
def test_every_way_in_a_note_is_read(line, ways):
    assert Z.ways_of({"note_strokes": {"right": [line]}}) == ways


def test_each_way_keeps_its_own_size():
    row = {"note_strokes": {"right": ['4" UP, 3" DN']}}
    assert Z.pipe_size(row, None, Z.UP)["inches"] == 4.0 and Z.pipe_size(row, None, Z.DOWN)["inches"] == 3.0


def _roof(r):
    return dict(r, plumbing_sheet="P-10R", plumbing_page_id="P-10R", a_sheet=arch("R"))


def test_a_vent_the_roof_plan_marks_vtr_goes_through_the_roof():
    d = P.build_floors(plumbing=[_roof(riser("1", "V-1", "vent", 100, 100, '4" VTR'))], structure=[], scales={"AR": PPI})
    s, = d[0]["sleeves"]
    assert d[0]["floor"]["key"] == "roof" and "roof" in s["passes"]["text"]


# ── the size of the holes ──────────────────────────────────────────────────

@pytest.mark.parametrize("text", [
    'SLEEVES THROUGH FLOORS FOR PIPES 4" AND LARGER SHALL BE 2" LARGER THAN THE PIPE.',
    'SLEEVES THROUGH FLOOR SLABS FOR SPRINKLER PIPING SHALL BE 2" LARGER THAN THE PIPE.',
    'FLOOR OPENINGS SHALL NOT BE MORE THAN 2" LARGER THAN THE PIPE.',
    'SLEEVES THROUGH FLOORS SHALL BE A MAXIMUM OF 1" LARGER THAN THE PIPE.'])
def test_a_note_for_some_pipes_or_with_a_most_is_quoted_and_asked(text):
    r = Z.rule_for(Z.rules_in(text, "P-001"))
    assert r["source"] == "none" and "P-001" in r["why"] and "2\"" in r["why"].replace('1"', '2"')


@pytest.mark.parametrize("text,size,hole", [("SLEEVES THROUGH FLOORS SHALL BE TWO PIPE SIZES LARGER THAN THE PIPE.", 4.0, 6.0), ("SLEEVES IN SLABS SHALL BE TWO (2) INCHES LARGER THAN THE PIPE SIZE.", 4.0, 6.0),
                                            ('SLEEVES THROUGH FLOORS: PIPE DIAMETER + 2".', 4.0, 6.0)])
def test_a_rule_in_words_is_read(text, size, hole):
    r = Z.rule_for(Z.rules_in(text, "S-001"))
    assert r["source"] == "project_note" and Z.hole_for({"status": "printed", "inches": size}, r)["d_in"] in (hole, hole + 2.0)


def test_a_sentence_about_sleeves_that_gives_no_rule_we_can_read_is_shown():
    r = Z.rule_for(Z.rules_in("PROVIDE OVERSIZED SLEEVES THROUGH FLOOR SLABS AS REQUIRED FOR PROPER CLEARANCE.", "P-001"))
    assert r["source"] == "none" and "OVERSIZED SLEEVES" in r["why"] and "no note" not in r["why"]


def test_a_rule_a_person_picked_says_the_projects_note_and_can_go_back_to_it():
    note = Z.rules_in('SLEEVES THROUGH FLOORS SHALL BE 1" LARGER THAN THE PIPE SIZE.', "P-001")
    docs = [build([riser("2", "S-1", "sanitary", 100, 100, '4" UP&DN')], rules=note, rule={"add_in": 3.0, "by": "A B", "at": "2026-12-24T10:00:00"})["2"]]
    p = W.list_payload(docs, {}, sets=[], track="filed", made_at="", date="")["rule"]
    assert p["project_note"]["sheet"] == "P-001" and "December 24, 2026" in H.rule_words(docs[0]["hole_rule"])


# ── what stands in the way ─────────────────────────────────────────────────

def test_a_sleeve_without_a_size_is_still_checked_against_the_others():
    d = build([riser("2", "S-1", "sanitary", 100, 100, "UP&DN"), riser("2", "V-1", "vent", 102, 100, "UP&DN")])["2"]
    t, = [t for t in d["trouble"] if t["kind"] == "sleeve"]
    assert t["sleeve_nos"] == [1, 2] and t["certain"] is False
    assert any("no size" in n for n in H.note_lines(d))


def test_the_edge_of_the_hole_counts_not_its_centre():
    d = build([riser("2", "S-1", "sanitary", 100, 39 + 18, '10" UP&DN')], structure=[member("2", "column", 94, 0, 106, 18, tag="C1")], rule={"add_in": 2.0}, floors="2")["2"]
    assert [t["kind"] for t in d["trouble"]] == ["near_column"]


def test_no_framing_plan_is_never_an_all_clear():
    d = build([riser("2", "S-1", "sanitary", 100, 100, '4" UP&DN')], structure=[])["2"]
    said = words(d)
    assert "NOT CHECKED" in said and "No sleeve on this sheet touches" not in said
    p = W.floor_payload(H.in_plain_words(d), {})
    assert p["checked"]["framing"] is False
    row = W.list_payload([d], {}, sets=[], track="filed", made_at="", date="")["floors"][0]
    assert row["checked"] is False


def test_the_all_clear_says_what_was_looked_at():
    d = build([riser("2", "S-1", "sanitary", 100, 110, '1" UP&DN')])["2"]
    assert not d["trouble"] and "7 columns" in words(d)


# ── what the drawing is and is not ─────────────────────────────────────────

def test_the_title_says_plumbing_and_the_other_trades_sheets_are_named():
    others = {"floors": {"2": [{"sheet_number": "M-102", "title": "2ND FLOOR HVAC PLAN", "trade": "M"}, {"sheet_number": "SP-202", "title": "2ND FLOOR SPRINKLER PLAN", "trade": "SP"}]}, "diagrams": ["P-300", "P-301"]}
    d = build([riser("2", "S-1", "sanitary", 100, 100, '4" UP&DN')], others=others)["2"]
    said = words(d)
    assert "PLUMBING SLEEVE PLAN" in said and "M-102" in said and "SP-202" in said and "P-300" in said
    assert "M-102" in " ".join(W.floor_payload(d, {})["not_in"])


def test_the_reading_names_the_other_trades_sheets_of_each_floor():
    pages = [{"page_id": "m2", "sheet_number": "M-102", "sheet_title": "2ND FLOOR HVAC PLAN", "discipline": "ME"}, {"page_id": "p3", "sheet_number": "P-300", "sheet_title": "SANITARY RISER DIAGRAM", "discipline": "PL"},
             {"page_id": "sp2", "sheet_number": "SP-202", "sheet_title": "SECOND FLOOR PLAN", "discipline": "SP"}, {"page_id": "a2", "sheet_number": "A-102", "sheet_title": "SECOND FLOOR PLAN", "discipline": "AR"}]
    o = P.other_sheets(pages)
    assert [x["sheet_number"] for x in o["floors"]["2"]] == ["M-102", "SP-202"] and o["diagrams"] == ["P-300"]


def test_the_comparison_with_the_jobs_own_sheet_is_never_in_a_customers_file():
    d = build([riser("2", "S-1", "sanitary", 100, 100, '4" UP&DN')])["2"]
    d["comparison"] = {"sheet": {"sheet_number": "SL-102"}, "on_sheet": 1, "same": [1], "moved": [], "missing": [], "extra": [], "wrong_size": [], "place_only": [], "tolerance_in": 2.0, "text": "Of 1 holes"}
    assert "SL-102" not in words(d) and "OWN SLEEVE SHEET" not in words(d)
    assert not any("job" in n.lower() for n in cells(d).sheetnames)


def _row(n=2):
    """Two pipes side by side with one note that names both."""
    more = dict(group_systems=["sanitary", "vent"], row_size=2, note_lines=['4" S UP&DN', '2" V UP&DN'], pipe_systems=[], tag_system=None, note_strokes=None)
    return [dict(riser("2", "R-1", None, 100 + 9 * i, 100, None), **more, row_index=i, system=None) for i in range(n)]


def test_a_match_by_place_alone_is_not_called_the_same():
    d = build([*_row(1), riser("2", "S-1", "sanitary", 200, 100, '4" UP&DN')])["2"]
    assert any(s["service"].startswith("one of") for s in d["sleeves"])
    holes = [{"floor": "2", "system": "sanitary", "footprint_arch": {"x": s["at_pt"][0], "y": s["at_pt"][1]}, "a_sheet": arch("2"), "sheet": {"sheet_number": "SL"}} for s in d["sleeves"]]
    c = C.compare(d, holes)
    assert len(c["same"]) == 1 and len(c["place_only"]) == 1


def test_a_floor_with_nothing_to_draw_is_a_line_on_one_sheet_not_a_sheet_of_its_own():
    d = build([riser("1", "S-1", "sanitary", 100, 100, '4" UP'), riser("2", "S-1", "sanitary", 100, 100, '4" UP&DN')])
    empty = dict(d["1"], sleeves=[], frame=dict(d["1"]["frame"], ppi=None, a_page_id=None, a_sheet=None), reason="no architect's plan of this floor could be paired with the plumbing plan.")
    assert W.nothing_to_draw(empty) and not W.nothing_to_draw(d["2"])
    import pypdfium2 as pdfium
    f = pdfium.PdfDocument(W.cover([empty], META))
    try:
        t = " ".join(f[0].get_textpage().get_text_range().split())
        assert len(f) == 1 and "FLOORS WITHOUT A DRAWING" in t and "paired" in t and H.DRAFT in t
    finally:
        f.close()
    assert "None" not in words(empty)


def test_the_other_end_of_a_drawn_pipe_is_not_counted_as_not_placed():
    d = build([riser("1", "W-1", "hot water", 200, 100, '1" UP'), *_aside("2", "W-1", (200, 214)), riser("2", "V-9", "vent", 300, 200, None)])["2"]
    assert d["counts"]["not_placed"] == 1 and [n["tag"] for n in d["not_placed"] if n["settled"]] == ["W-1"]
    said = words(d)
    assert "NOT PLACED 1" in said and "NOT THROUGH THIS SLAB" in said
    assert W.list_payload([d], {}, sets=[], track="filed", made_at="", date="")["floors"][0]["not_placed"] == 1


def test_the_row_question_says_which_riser_on_which_sheet_and_has_a_picture():
    row = _row()
    d = build([*row, riser("2", "S-1", "sanitary", 200, 100, '4" UP&DN')])["2"]
    q = next(q for q in d["questions"] if q["id"] == "row_order")
    assert "P-102" in q["text"] and q["at_pt"] and len(W.places_of(d, "yes_no")) == 1
    assert next(x for x in W.floor_payload(d, {})["questions"] if x["id"] == "row_order")["n"] == 1


def test_drain_stacks_that_start_on_the_lowest_slab_carry_a_warning():
    d = build([riser("1", "S-1", "sanitary", 100, 100, '4" UP')], floors="1")["1"]
    assert not d["sleeves"] and any("under the slab" in n and "S-1" in n for n in d["notes"])


# ── grid lines ─────────────────────────────────────────────────────────────

def test_grid_lines_that_were_left_out_are_named():
    g = dict(GRID, left_out=[{"name": "C.5", "why": "no printed dimension proves its place"}])
    d = build([riser("2", "S-1", "sanitary", 100, 100, '4" UP&DN')], grids={"S2": g})["2"]
    assert "C.5" in words(d) and any("C.5" in str(c.value) for row in cells(d)["Notes"].iter_rows() for c in row) and b"C.5" in D.dxf(d, META)


def _wings():
    """Two wings: the second turned by 30 degrees far to the right, its own lines named 1, 2 and D, E."""
    import math
    out = [dict(ln) for ln in GRID["lines"]]
    c, s = math.cos(math.radians(30)), math.sin(math.radians(30))

    def line(n, fam, a, b, deg):
        put = lambda p: [1500 + p[0] * c - p[1] * s, p[0] * s + p[1] * c]
        return {"name": n, "family": fam, "p1_pt": put(a), "p2_pt": put(b), "angle_deg": deg, "curved": False}
    out += [line("1", 2, (0, -50), (0, 400), 120.0), line("8", 2, (300, -50), (300, 400), 120.0), line("D", 3, (-50, 0), (400, 0), 30.0), line("E", 3, (-50, 300), (400, 300), 30.0)]
    return dict(GRID, lines=out)


def test_a_name_two_lines_have_is_never_used_for_a_dimension():
    at = (10.0, 150.0)                                       # right beside line 1 of the first wing
    dims = G.to_grid(at, _wings(), PPI)
    assert dims["x"]["grid"] != "1"
    d = build([riser("2", "S-1", "sanitary", 7, 100, '4" UP&DN')], grids={"S2": _wings()})["2"]
    assert any(x["name"] == "1" and "two" in x["why"] for x in d["grids"]["left_out"])


def test_a_floor_with_two_wings_has_its_zero_where_two_lines_cross():
    d = build([riser("2", "S-1", "sanitary", 100, 100, '4" UP&DN')], grids={"S2": _wings()})["2"]
    t = D.dxf(d, META).decode("ascii")
    assert "No grid line" not in t and "cross" in t


# ── small things a reader sees ─────────────────────────────────────────────

def test_an_empty_cell_stays_empty():
    r = dict(riser("2", "S-1", "sanitary", 100, 100, '4" UP&DN'), tag_id=None)
    assert not any(c.value == "'" for ws in cells(build([r])["2"]) for row in ws.iter_rows() for c in row)


def test_the_plan_is_not_cut_where_the_building_goes_on():
    """A building much wider than the part with columns: the box holds all of its walls, not the middle of them."""
    import numpy as np
    doc = build([riser("2", "S-1", "sanitary", 100, 100, '4" UP&DN')])["2"]
    p = H._Plan(doc, {})
    rng = np.random.default_rng(3)
    dense = [np.array([[x, y], [x + 20, y]]) for x, y in zip(rng.uniform(0, 900, 4000), rng.uniform(0, 400, 4000))]
    wing = [np.array([[x, y], [x + 30, y]]) for x in range(900, 1500, 30) for y in (0, 400)] + [np.array([[-600 + 30 * i, y], [-570 + 30 * i, y]]) for i in range(20) for y in (0, 400)]
    p.rooms = dense + wing
    x0, _y0, x1, _y1 = p._box()
    assert x0 <= -600 and x1 >= 1500


def test_words_a_builder_reads():
    assert H.S_TAG * 0.716 >= 6.75 and H.S_DIM * 0.716 >= 6.75 and min(H.LETTERS) * 0.716 >= 6.75      # 3/32 of an inch, capital letters
    d = build([riser("1", "S-1", "sanitary", 100, 100, '4" UP'), riser("2", "S-1", "sanitary", 100, 100, '4" UP&DN')])["2"]
    said = words(d)
    assert "goes on" not in said and "two floors" not in said and "both plans" in said


def test_what_a_file_keeps_outside_the_page_does_not_cut_the_building():
    import numpy as np
    outer = np.array([[40, 40], [1900, 40], [1900, 1400], [40, 1400], [40, 40]], float)
    stray = np.array([[60, 40], [60, -1200], [1900, -1200]], float)          # joined to the building, and off the page
    x0, y0, x1, y1 = H._building([outer, stray], [(900, 700)])
    assert x0 <= 41 and y0 <= 41 and x1 >= 1899 and y1 >= 1399 and y0 >= 0


def test_an_unread_mark_is_never_written_over_and_may_be_crossed_by_a_line():
    from lib import plan_sleeve_place_text as Q
    t = Q.Taken((0, 0, 500, 500))
    t.add(("mark", 0), [(94, 94, 106, 106)], open=True)
    assert t.cost([], [(50, 100, 150, 100)]) == 0 and t.cost([(90, 95, 140, 105)], []) >= Q.TEXT


def test_a_floor_with_no_sleeve_and_no_mark_to_show_is_a_line_on_the_cover_list():
    doc = {"sleeves": [], "frame": {"ppi": 1.5}, "not_placed": [{"tag": "V-1", "at_pt": [1, 1], "mark": False}]}
    assert W.nothing_to_draw(doc)
    doc["not_placed"][0]["mark"] = True
    assert not W.nothing_to_draw(doc)


def test_a_refused_sheet_is_named_once():
    bad = dict(riser("2", "S-1", "sanitary", 100, 100, '4" UP&DN'), placement_refused="P-102: its title names 2 levels", at_arch=None)
    said = build([riser("1", "S-1", "sanitary", 100, 100, '4" UP'), bad])["2"]["reason"]
    assert "P-102 was not used: its title names 2 levels" in said and "P-102: its" not in said
