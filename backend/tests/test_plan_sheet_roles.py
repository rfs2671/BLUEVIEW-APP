"""Sheets read by number and title together (lib.plan_sheet_roles): another office's numbering."""
from lib import plan_areas, plan_derive as D
from lib import plan_sheet_roles as R


def pg(num, title, disc="AR", page=1, f="AR.pdf"):
    return {"sheet_number": num, "sheet_title": title, "discipline": disc, "page_number": page,
            "file_name": f, "page_id": f"{f}{page}", "file_id": f}


LEGION = [pg("A-300.00", "PROPOSED 1ST FLOOR PLAN", page=9),
          pg("A-300.00", "PROPOSED TYP.2ND/3RD FLOOR", page=10),
          pg("A-300.00", "PROPOSED 4TH FLOOR", page=11),
          pg("A-300.00", "ROOF AND BULKHEAD PLAN", page=12),
          pg("A-300.00", "SECTIONS", page=16),
          pg("EL.30.27", "FRONT & REAR ELEVATION", "EL", page=13),
          pg("M-300.00", "MECHANICAL 1ST TO 3RD FLOOR PLAN", "ME", 3, "MH.pdf"),
          pg("S-200.00", "2ND FLOOR FRAMING PLAN", "ST", 4, "ST.pdf"),
          pg("P-301.00", "PLUMBING 1ST - 3RD FLOOR PLANS", "PL", 3, "PL.pdf")]


def test_levels_from_titles():
    assert R.title_levels("PROPOSED 1ST FLOOR PLAN") == ["1"]
    assert R.title_levels("MECHANICAL 1ST TO 3RD FLOOR PLAN") == ["1", "2", "3"]
    assert R.title_levels("5TH, 6TH, 7TH FLOOR") == ["5", "6", "7"]
    assert R.title_levels("PROPOSED TYP.2ND/3RD FLOOR") == ["2", "3"]
    assert R.title_levels("FIRST UNDERGROUND FLOOR") == ["cellar"]
    assert R.title_levels("ROOF AND BULKHEAD PLAN") == ["bulkhead", "roof"]
    assert R.title_levels("FLOOR PLAN") == []


def test_discipline_and_role_come_from_number_and_title_together():
    c = R.classify_sheet(pg("S-300.00", "ELEVATIONS", "AR"))
    assert c["discipline"] == "S" and not c["plan"]          # the index said AR; the number says S
    c = R.classify_sheet(pg("S-300.00", "MECHANICAL 1ST FLOOR PLAN", "ME"))
    assert c["discipline"] is None and "no discipline" in c["why"]
    c = R.classify_sheet(pg(None, "PROPOSED 2ND FLOOR PLAN"))
    assert (c["discipline"], c["plan"], c["levels"]) == ("A", True, ["2"])
    assert "from the index" in c["why"]
    assert not R.classify_sheet(pg("A-301", "KITCHEN KEY PLAN"))["plan"]
    assert not R.classify_sheet(pg("A-301", "REFLECTED CEILING PLAN"))["plan"]


def test_a_set_not_numbered_a1xx_reads_its_architectural_plans_alone():
    got = D.pair_plan_sheets(LEGION)
    assert got["pairs"] == []
    only = {p["sheet_number"] for p in got["arch_only"]}
    assert only == {"A-300.00 (p9)", "A-300.00 (p11)"}        # one number on four plans: the page tells them apart
    assert {p["printed_sheet_number"] for p in got["arch_only"]} == {"A-300.00"}
    assert [p["page_number"] for p in got["multi_level"]] == [10, 12]
    assert all(p["sheet_reading"]["why"] for p in got["arch_only"])
    # the mechanical plan is read by its printed floor title (counted at building scope, never
    # placed): it is handed on as unpaired, and the pass refuses it by name when it names several
    # floors without ONE drawing titled for them all (plan_glyph_pass.resolve_arch_only)
    assert [p["sheet_number"] for p in got["unpaired_mech"]] == ["M-300.00"]
    assert got["unpaired_mech"][0]["generic_numbering"] is True
    assert not [r for r in got["refused"] if r[2] == "mechanical"]
    # the structural, plumbing and elevation sheets are no architectural plan
    assert not any(r[0]["sheet_number"].startswith(("S-", "P-", "EL")) for r in got["refused"])


def test_two_plans_for_one_level_are_both_refused():
    got = D.pair_plan_sheets([pg("A-101", "FIRST FLOOR PLAN", page=1), pg("A-101", "1ST FLOOR PLAN", page=2),
                              pg("A-102", "SECOND FLOOR PLAN", page=3)])
    assert [p["page_number"] for p in got["arch_only"]] == [3]
    assert len([r for r in got["refused"] if "claimed by more than one" in r[1]]) == 2
    assert all(r[2] == "architectural" for r in got["refused"])


def test_an_unnumbered_plan_with_no_level_is_refused_by_name():
    got = D.pair_plan_sheets([pg(None, "FLOOR PLAN", page=4)])
    assert got["arch_only"] == [] and "names no level" in got["refused"][0][1]


def test_the_boyland_series_keeps_the_old_reading():
    pages = [pg("A-100.00", "FIRST FLOOR PLAN"), pg("M-100.00", "FIRST FLOOR HVAC PLANS", "ME", 2, "MH.pdf"),
             pg("A.1.1", "FLOOR PLAN", page=5)]
    got = D.pair_plan_sheets(pages)
    assert [(a["sheet_number"], m["sheet_number"]) for a, m in got["pairs"]] == [("A-100.00", "M-100.00")]
    assert "arch_only" not in got and any(r[0]["sheet_number"] == "A.1.1" for r in got["refused"])


class VP:
    def __init__(self, title, box):
        self.title, self.drawing_bbox, self.note = title, box, object()


def test_viewports_separate_with_proof_or_refuse():
    info = R.classify_sheet(pg("A-301.00", "PROPOSED 5TH, 6TH, 7TH FLOOR PLAN"))
    vps = [VP("5TH FLOOR PLAN", (0, 0, 500, 500)), VP("6TH FLOOR PLAN", (600, 0, 1100, 500)),
           VP("7TH FLOOR PLAN", (1200, 0, 1700, 500))]
    got, why = R.separate_viewports(info, vps, 2592, 1728)
    assert [g["level"] for g in got] == ["5", "6", "7"]
    assert R.separate_viewports(info, vps[:2], 2592, 1728)[0] is None            # one level has no drawing
    whole = [VP("5TH FLOOR", (0, 0, 2500, 1700))] + vps[1:]
    assert R.separate_viewports(info, whole, 2592, 1728)[0] is None
    typ = R.classify_sheet(pg("A-300.00", "PROPOSED TYP.2ND/3RD FLOOR"))
    assert "TYP." in R.separate_viewports(typ, vps[:2], 2592, 1728)[1]
    overlap = [VP("5TH FLOOR PLAN", (0, 0, 700, 500)), VP("6TH FLOOR PLAN", (600, 0, 1100, 500)), vps[2]]
    assert "overlap" in R.separate_viewports(info, overlap, 2592, 1728)[1]


def _wb(text, x, y=100, h=8):
    out, x0 = [], x
    for t in text.split():
        w = 4.2 * len(t)
        out.append((t, x0, y, x0 + w, y + h, "ltr"))
        x0 += w + 3
    return out


def test_a_room_area_printed_on_one_line_is_read_and_a_sentence_is_not():
    got = plan_areas.printed_areas(_wb("LIVING AREA 236 SQ. FT.", 10))
    assert [(p.kind, p.name, p.value) for p in got] == [("room", "LIVING AREA", 236.0)]
    assert plan_areas.printed_areas(_wb("STAIR AREAS: 71 SQ. FT.", 10)) == []


class _Pg:
    def __init__(self, box):
        self._box = box


def test_a_page_whose_box_does_not_start_at_zero_is_refused_by_name():
    from lib import plan_glyph_pass as G
    assert G._frame_why(_Pg((0.0, 0.0, 2592.0, 1728.0))) is None
    assert "(-1296, -864)" in G._frame_why(_Pg((-1296.0, -864.0, 1296.0, 864.0)))
    pages = [dict(pg(None, "PROPOSED 1ST FLOOR PLAN", page=14), sheet_reading={"levels": ["1"]})]
    got, paired, framed = G.resolve_arch_only(
        {"arch_only": pages, "multi_level": [], "refused": []}, lambda p: _Pg((-1296.0, -864.0, 1.0, 1.0)))
    assert got == [] and len(framed) == 1 and paired["refused"][0][2] == "architectural"
    assert "different frames" in paired["refused"][0][1]


def test_stated_only_names_rooms_and_skips_table_cells():
    class P:
        directed_word_boxes = (_wb("LIVING ROOM 178.53 SF", 10) + _wb("TOTAL WINDOW 102 SF", 10, y=300))
    got = plan_areas.stated_only(P(), "no room map")
    assert [(r["name"], r["printed"], r["status"], r["computed"]) for r in got if not r.get("left_out")] == \
        [("LIVING ROOM", 178.53, "refused", None)]
    # the window total is no room: never counted, and listed with its reason instead of dropped in silence
    assert [(r["printed"], r["left_out"]) for r in got if r.get("left_out")] == [(102.0, "note")]


# Baily's live index: A-1xx.yy plans, mechanical plans numbered M-3xx.yy whose
# titles carry NO word PLAN ("MECHANICAL 1ST FLOOR"), and mechanical sheets
# that are not plans of a level.
BAILY_LIVE = (
    [pg(f"A-10{k}.00", t, page=13 + k) for k, t in
     ((1, "PROPOSED 1ST FLOOR PLAN"), (2, "PROPOSED 2ND FLOOR PLAN"), (3, "PROPOSED 3RD FLOOR PLAN"),
      (4, "PROPOSED 4TH FLOOR PLAN"), (5, "PROPOSED 5TH, 6TH, 7TH FLOOR PLAN"),
      (6, "PROPOSED ROOF PLAN"))]
    + [pg(n, t, "ME", 3 + k, "MH.pdf") for k, (n, t) in enumerate(
        (("M-300.00", "MECHANICAL 1ST FLOOR"), ("M-301.00", "MECHANICAL 2ND FLOOR"),
         ("M-302.00", "MECHANICAL 3RD FLOOR"), ("M-303.00", "MECHANICAL 4TH FLOOR"),
         ("M-304.00", "MECHANICAL 5TH, 6TH, 7TH FLOOR"), ("M-305.00", "MECHANICAL ROOF")))]
    + [pg("M-200.00", "NOTES AND LIST", "ME", 1, "MH.pdf"), pg("M-400.00", "DETAIL", "ME", 9, "MH.pdf"),
       pg("M-500.00", "RISER DIAGRAM", "ME", 10, "MH.pdf"), pg("M-600.00", "SCHEDULE", "ME", 11, "MH.pdf")])


def test_a_set_whose_mechanical_plans_have_bare_level_titles_reads_its_architectural_plans():
    got = D.pair_plan_sheets(BAILY_LIVE)
    assert not any("no mechanical partner" in r[1] for r in got["refused"])
    assert "arch_only" in got                                  # the generic route, not the strict one
    assert [p["sheet_number"] for p in got["arch_only"]] == [f"A-10{k}.00" for k in (1, 2, 3, 4, 6)]
    assert [p["sheet_number"] for p in got["multi_level"]] == ["A-105.00"]
    assert not [r for r in got["refused"] if r[2] == "mechanical"]
    # the six mechanical plans are read by their floor title; not notes, details, risers or schedules
    assert [p["sheet_number"] for p in got["unpaired_mech"]] == [f"M-30{k}.00" for k in range(6)]
    assert [p["sheet_reading"]["levels"] for p in got["unpaired_mech"]] == \
        [["1"], ["2"], ["3"], ["4"], ["5", "6", "7"], ["roof"]]


def test_one_m1xx_sheet_keeps_the_strict_reading_even_with_bare_level_mechanical_titles():
    pages = BAILY_LIVE + [pg("M-101.00", "FIRST FLOOR PLAN", "ME", 12, "MH.pdf")]
    got = D.pair_plan_sheets(pages)
    # the strict pairing still pairs; a floor plan without a partner is read alone, not refused
    assert [(a["sheet_number"], m["sheet_number"]) for a, m in got["pairs"]] == [("A-101.00", "M-101.00")]
    assert "A-102.00" in [p["sheet_number"] for p in got["arch_only"]]
    assert not any("has no mechanical partner" in r[1] for r in got["refused"])
