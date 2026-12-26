"""The takeoff's wall, plumbing stack and structure sheets
(lib/plan_takeoff_trades.py, wired into lib/plan_takeoff_export.build/write).

Small fakes, no database, no PDF. Each test names the claim it holds."""
import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lib import plan_takeoff_export as X  # noqa: E402
from lib import plan_takeoff_trades as T  # noqa: E402

SCALE = '1/4" = 1\'-0"'      # 1.5 pt per inch: 18 pt per foot


def wall(rid, wt, lf, *, opening=0.0, status="typed", pieces=None, sheet="A-101.00", track="filed",
         scale=SCALE, rect=None, axis="h", page="pg1", ordinal=0):
    pieces = pieces or [[100.0, 100.0, 100.0 + lf * 18, 116.0]]
    xs = [p[0] for p in pieces] + [p[2] for p in pieces]
    ys = [p[1] for p in pieces] + [p[3] for p in pieces]
    return {"_id": rid, "record_type": "wall", "status": status, "page_id": page, "file_id": "f1",
            "file_name": "AR.pdf", "page_number": 1, "sheet_number": sheet, "sheet_title": "SECOND FLOOR PLAN",
            "ordinal": ordinal,
            "payload": {"kind": "wall", "track": track, "drawing_track": track, "wall_type": wt, "lf": lf,
                        "drawn_lf": lf, "joint_lf": 0.0, "opening_lf": opening, "axis": axis,
                        "rect": rect or [min(xs), min(ys), max(xs), max(ys)], "pieces": pieces,
                        "tags": [wt] if wt else [], "scale_text": scale, "viewport": "PLAN",
                        # the legend entry its trades come from (2026-12-24): with none, a length and no trade
                        **({"legend": {"sheet": "A-400.00", "materials": ["studs", "gypsum"], "boards": []}} if wt else {}),
                        "why": "" if status == "typed" else "no wall-type tag reaches this wall"}}


def opening(tag, bbox, *, family="INTERIOR DOOR SCHEDULE", track="filed", page="pg1", status="resolved"):
    return {"record_type": "glyph", "page_id": page, "sheet_number": "A-101.00", "label": tag,
            "glyph_status": status,
            "payload": {"kind": "opening", "family": family, "track": track, "symbol_bbox": bbox,
                        "symbol_at": [bbox[0], bbox[1]]}}


def by(lines, basis_start, **kw):
    return [ln for ln in lines if ln.basis.startswith(basis_start)
            and all(getattr(ln, k) == v for k, v in kw.items())]


# ── walls ─────────────────────────────────────────────────────────────────

def test_gross_and_net_are_separate_lines_and_no_square_feet():
    # one run, 20 ft drawn + a 3 ft doorway bridged inside it: pieces 0-8ft, 11-23ft
    pieces = [[100.0, 100.0, 244.0, 116.0], [298.0, 100.0, 514.0, 116.0]]   # gap 54pt = 3 ft
    w = wall("w1", "P2", 27.0, opening=3.0, pieces=pieces)
    d = opening("B", [244.0, 100.0, 298.0, 160.0])                           # door box 3 ft wide
    r = T.build(wall_rows=[w], opening_rows=[d])
    gross = by(r.lines, "Gross", item="Wall type P2")[0]
    net = by(r.lines, "Net", item="Wall type P2")[0]
    hdr = by(r.lines, "Openings matched", item="Wall type P2")[0]
    assert gross.qty == 30.0 and net.qty == 27.0 and hdr.qty == 3.0
    assert {l.unit for l in r.lines} == {"LF"}, "no square feet: no height is proven"
    assert "square feet not given" in net.note


def test_a_doorway_no_symbol_holds_is_not_deducted_and_a_symbol_on_no_doorway_is_listed():
    pieces = [[100.0, 100.0, 244.0, 116.0], [298.0, 100.0, 514.0, 116.0]]
    w = wall("w1", "P2", 27.0, opening=3.0, pieces=pieces)
    far = opening("B", [900.0, 100.0, 954.0, 160.0])
    r = T.build(wall_rows=[w], opening_rows=[far])
    net = by(r.lines, "Net")[0]
    assert net.qty == 30.0 and "no door or window symbol" in net.note
    assert [o.matched for o in r.openings] == [False]
    assert "nothing is deducted" in r.openings[0].note


def test_a_symbol_not_as_wide_as_the_doorway_is_not_matched():
    pieces = [[100.0, 100.0, 244.0, 116.0], [298.0, 100.0, 514.0, 116.0]]
    w = wall("w1", "P2", 27.0, opening=3.0, pieces=pieces)
    wide = opening("D2", [230.0, 100.0, 330.0, 160.0])        # 100 pt = 5.6 ft under a 3 ft gap
    r = T.build(wall_rows=[w], opening_rows=[wide])
    assert by(r.lines, "Net")[0].qty == 30.0 and not r.openings[0].matched


def test_a_window_inside_one_run_is_deducted_by_position():
    w = wall("w1", "W1", 20.0)                                  # 360 pt run
    win = opening("W1", [200.0, 100.0, 290.0, 107.0], family="WINDOW SCHEDULE")   # 90 pt = 5 ft
    r = T.build(wall_rows=[w], opening_rows=[win])
    assert by(r.lines, "Gross")[0].qty == 20.0 and by(r.lines, "Net")[0].qty == 15.0
    assert r.openings[0].matched and r.openings[0].width_ft == 5.0


def test_a_wall_no_tag_reaches_is_a_type_not_shown_line_of_the_total():
    # 2026-12-23 (walls on any set, step 4): a wall no tag reaches is never typed by its look; its length is stated under
    # "Walls, type not shown", a line of the floor's total - no longer a refusal outside it
    r = T.build(wall_rows=[wall("w1", "P2", 10.0), wall("w2", None, 7.5, status="untyped", pieces=[[100.0, 400.0, 235.0, 416.0]])])   # (a wall of its own place)
    assert sorted((l.item, l.qty) for l in by(r.lines, "Gross")) == [("Wall type P2", 10.0), ("Walls, type not shown", 7.5)]
    assert not [l for l in r.refused if l.item == "Wall, no type"]
    tot = {(t.item, t.qty) for t in r.totals if t.basis.startswith("Gross")}
    assert tot == {("Wall type P2", 10.0), ("Walls, type not shown", 7.5)}


def test_an_untyped_wall_with_no_scale_is_still_refused():
    r = T.build(wall_rows=[wall("w1", "P2", 10.0), wall("w2", None, 7.5, status="untyped", scale="")])
    ref = [l for l in r.refused if l.item == "Wall, no type"]
    assert len(ref) == 1 and "no verified scale" in ref[0].reason or "no wall-type tag" in ref[0].reason
    assert [l.qty for l in by(r.lines, "Gross")] == [10.0]


def test_a_row_with_no_scale_is_refused_never_stated():
    r = T.build(wall_rows=[wall("w1", "P2", 10.0, scale="")])
    assert not r.lines and "no verified scale" in r.refused[0].reason


def test_a_refused_viewport_and_an_unattached_tag_are_refused_lines():
    rv = wall("rv", None, 0.0)
    rv["payload"].update(kind="refused_viewport", why="scale not verified: no title bar", viewport="",
                         wall_line_paper_pt=900.0)
    ut = wall("ut", None, 0.0)
    ut["payload"].update(kind="unattached_tag", tag="W2", why="no leader, and the diamond touches 0 walls")
    r = T.build(wall_rows=[wall("w1", "P2", 10.0), rv, ut])
    reasons = " | ".join(l.reason for l in r.refused)
    assert "scale not verified" in reasons and "tag names no wall" in reasons
    tot = [t for t in r.totals if t.basis.startswith("Gross")][0]
    assert "drawing with unverified scale" in tot.missing


def test_tracks_are_never_added_and_each_total_is_per_track():
    a = wall("a", "P2", 10.0, track="filed", page="pa")
    b = wall("b", "P2", 12.0, track="post_co", page="pb")
    b["payload"]["drawing_track_label"] = "the owner's post-CO set"
    r = T.build(wall_rows=[a, b])
    tots = [t for t in r.totals if t.basis.startswith("Gross")]
    assert sorted((t.track, t.qty) for t in tots) == [("the filed set", 10.0), ("the owner's post-CO set", 12.0)]
    assert not [t for t in r.totals if t.qty == 22.0]


def test_pt_per_inch_reads_a_printed_scale():
    assert T.pt_per_inch('1/4" = 1\'-0"') == 1.5
    assert abs(T.pt_per_inch('1/8" = 1\'-0"') - 0.75) < 1e-9
    assert T.pt_per_inch("") is None and T.pt_per_inch("NTS") is None


# ── registration ──────────────────────────────────────────────────────────

def test_registration_floors():
    ok = {"usable": True, "margin": 3.4, "best_peak_anchors": 1400, "anchors": 1400}
    assert T.registration_ok(ok)[0]
    assert not T.registration_ok(dict(ok, margin=1.514))[0]                  # under the legacy floor
    assert not T.registration_ok(dict(ok, usable=False, why_not=["two peaks tie"]))[0]
    assert not T.registration_ok(dict(ok, anchor_fraction=0.09, margin=2.0))[0]   # live floor
    assert T.registration_ok(dict(ok, anchor_fraction=0.12, margin=1.4))[0]
    assert not T.registration_ok(None)[0]


# ── stacks ────────────────────────────────────────────────────────────────

REG = {"usable": True, "margin": 3.4, "best_peak_anchors": 1400, "anchors": 1400, "rms_in": 0.08, "max_in": 0.8}
VOTE = "letter: S x44 of 44 renderings; number 2: 2 x121, 7 x13 of 148 renderings"


def stack(tag, sheet="P-201.00", track="filed", **kw):
    row = {"record_type": "stack", "track": track, "plumbing_sheet": sheet, "plumbing_file": "PL.pdf",
           "plumbing_page": 9, "arch_sheet": "A-100.00",
           "a_sheet": {"file_id": "f1", "sheet_title": "FIRST FLOOR PLAN", "sheet_number": "A-100.00"},
           "registration": REG, "tag_id": tag, "tag_letter": tag.split("-")[0], "tag_number": tag.split("-")[1],
           "tag_read": VOTE, "tag_system": "sanitary", "findings": None, "status": "located",
           "stack_at": [10.0, 10.0], "at_arch": [11.0, 11.0], "placement_refused": None,
           "pipe_drawn": "closed", "aim_off_pt": 1.0}
    row.update(kw)
    return row


def test_a_stack_is_verified_when_its_rows_prove_it_and_refused_by_name_otherwise():
    rows = [stack("S-2"), stack("S-2"),
            stack("S-3", tag_read="letter: S x44 of 44 renderings; number 3: 3 x40, 7 x5, 5 x4 of 108 renderings"),
            stack("V-1", findings=["V-1 points at a sanitary circle (P-Pipe-Sswr)"]),
            stack("S-9", tag_read="letter: S x20 of 20 renderings; number 9: 9 x3, 8 x3 of 40 renderings"),
            stack("W-5"),
            stack("S-4", registration=dict(REG, usable=False, why_not=["two peaks tie"])),
            stack("S-5", registration=dict(REG, margin=1.03)),
            stack("S-6", status="no_stack", reason="the arrow points at no pipe circle", stack_at=None, at_arch=None),
            {"record_type": "stack_crosscheck", "crosscheck": {"ids": {}, "on_plans_not_riser": ["W-5"]}}]
    r = T.build(stack_rows=rows)
    ok = {l.item: l.qty for l in r.lines}
    assert ok == {"Stack S-2": 2.0, "Stack S-3": 1.0}, ok       # S-3's vote wins: 40 of 49 readings, 8x the next
    why = {l.item: l.reason for l in r.refused}
    assert "disagree" in why["Stack V-1"]
    assert "vote is not decisive" in why["Stack S-9"]
    assert "no riser diagram" in why["Stack W-5"]
    assert "not usable" in why["Stack S-4"] and "margin 1.03" in why["Stack S-5"]
    assert "not located" in why["Stack S-6"]


def test_stack_totals_say_what_is_missing_and_a_riser_is_not_added_per_floor():
    rows = [stack("S-2", sheet="P-201.00"), stack("S-2", sheet="P-202.00"), stack("S-2", sheet="P-203.00"),
            stack("V-1", findings=["V-1 points at a sanitary circle"])]
    r = T.build(stack_rows=rows)
    ids = [t for t in r.totals if t.basis == "IDs"][0]
    floors = [t for t in r.totals if t.basis == "Floor locations"][0]
    assert ids.qty == 1.0 and floors.qty == 3.0
    assert "disagree" in ids.missing and "disagree" in floors.missing


# ── structure ─────────────────────────────────────────────────────────────

SREG = {"usable": True, "margin": 1.7, "best_peak_anchors": 90, "anchors": 90, "wall_share_best": 0.95,
        "wall_share_second": 0.2}


def member(el, *, tag=None, attrs=None, reg=SREG, placement="placed", refused=None, track="filed",
           sheet="S-101.00", note=None):
    return {"record_type": "structure", "track": track, "level": "FLOOR_1", "element": el, "tag": tag,
            "s_sheet": {"sheet_number": sheet, "sheet_title": "1ST FLOOR FRAMING PLAN", "file_name": "ST.pdf",
                        "page_number": 5},
            "a_sheet": {"sheet_number": "A-100.00", "file_id": "f1"}, "registration": reg,
            "placement": placement, "refused": refused, "attrs": attrs or {}, "structure_note": note}


def test_structure_counts_and_what_it_will_not_state():
    sw_attrs = {"system": "cfs_braced_frame", "length_in": 284.0, "schedule": {"STUDS": "6J12 @ 16"}}
    rows = [member("post", attrs={"size": "(2) 6J18", "in_shear_wall": None}),
            member("post", attrs={"size": "(2) 6J18", "in_shear_wall": None}),
            member("post", attrs={"size": "(2) 6J12", "in_shear_wall": "SW 3"}),
            member("shear_wall", tag="SW 3", attrs=sw_attrs),
            member("hold_down", tag="SW 3", attrs={"spec": [{"text": "S/HD8S"}]}),
            member("hold_down", tag="SW 9", attrs={"spec": [{"text": "S/HD8S"}]}),     # its wall is not a row
            member("beam", attrs={"size": None, "default": "(2) 800S162-54 BOX BEAM U.O.N.", "length_in": 75.8}),
            member("post", attrs={"size": "(2) 6J18"}, sheet="S-106.00", reg=dict(SREG, margin=1.514)),
            member("post", attrs={"size": "(2) 6J18"}, sheet="S-106.00", placement="refused",
                   refused="the offset holds 13 anchors")]
    r = T.build(structure_rows=rows)
    got = {(l.item, l.detail[:22]): l.qty for l in r.lines}
    assert got[("Post", "(2) 6J18")] == 2.0
    assert got[("Post", "in a shear wall: size ")] == 1.0, "a post in a shear wall: counted, size not stated"
    assert got[("Shear wall", "SW 3 (cfs_braced_frame")] == 1.0
    assert got[("Hold-down", "at SW 3: S/HD8S")] == 1.0
    assert not any("SW 9" in l.detail for l in r.lines)
    reasons = " | ".join(l.reason for l in r.refused)
    assert "its shear wall SW 9 is not verified" in reasons
    assert "margin 1.514 under 1.618" in reasons and "13 anchors" in reasons
    assert "scale was assumed" in reasons, "no beam or wall length is stated: the S sheet's scale is not verified"
    assert not [l for l in r.lines if l.unit == "LF"]
    post_tot = [t for t in r.totals if t.item == "Post"][0]
    assert post_tot.qty == 3.0 and "1 x" in post_tot.missing and post_tot.missing.count(" x ") == 2


def test_a_structure_row_per_the_filed_set_is_marked_and_never_added_to_it():
    a = member("post", attrs={"size": "(2) 6J18"})
    b = member("post", attrs={"size": "(2) 6J18"}, track="post_co",
               note="structure per filed set S-101.00; the owner's set has no structural sheets")
    r = T.build(structure_rows=[a, b])
    tracks = sorted({t.track for t in r.totals})
    assert len(tracks) == 2 and any("structure per the filed set" in t for t in tracks)
    assert all(t.qty == 1.0 for t in r.totals)


# ── the workbook ──────────────────────────────────────────────────────────

def test_the_workbook_has_the_trade_sheets_and_the_refusals_and_no_formula_errors():
    from openpyxl import load_workbook
    pieces = [[100.0, 100.0, 244.0, 116.0], [298.0, 100.0, 514.0, 116.0]]
    walls = [wall("w1", "P2", 27.0, opening=3.0, pieces=pieces), wall("w2", None, 4.0, status="untyped", pieces=[[100.0, 400.0, 172.0, 416.0]]),
             wall("w3", None, 4.0, status="ambiguous", pieces=[[100.0, 600.0, 172.0, 616.0]])]
    records = [opening("B", [244.0, 100.0, 298.0, 160.0])]
    tk = X.build(records, wall_rows=walls, stack_rows=[stack("S-2"), stack("V-1", findings=["x"])],
                 structure_rows=[member("post", attrs={"size": "(2) 6J18"})])
    wb = load_workbook(io.BytesIO(X.write(tk, project_name="T")))
    names = wb.sheetnames
    for n in ("Walls", "Plumbing stacks", "Structure", "Totals by drawing set", "Wall openings",
              "Not verified - refused"):
        assert X.details(n) in names, names
    walls_ws = wb[X.details("Walls")]
    basis = [c.value for c in walls_ws["C"]]
    assert any(str(b).startswith("Gross") for b in basis) and any(str(b).startswith("Net") for b in basis)
    refused = " ".join(str(c.value) for row in wb[X.details("Not verified - refused")].iter_rows() for c in row)
    # the untagged wall is a line of the walls sheet (type not shown); the ambiguous one is refused with its reason
    assert "Walls, type not shown" in [c.value for c in walls_ws["A"]] + [c.value for c in walls_ws["B"]]
    assert "ambiguous between two types" in refused and "V-1" in refused
    for ws in wb:
        for row in ws.iter_rows():
            for c in row:
                assert not (isinstance(c.value, str) and c.value.startswith("=")), (ws.title, c.value)
                assert c.value not in ("#REF!", "#DIV/0!", "#VALUE!", "#NAME?", "#N/A")


def test_build_without_the_new_rows_is_what_it_was():
    tk = X.build([])
    assert tk.trades is None
    wb_bytes = X.write(tk, project_name="T")
    from openpyxl import load_workbook
    assert X.details("Walls") not in load_workbook(io.BytesIO(wb_bytes)).sheetnames


# ── the route ─────────────────────────────────────────────────────────────

def test_the_route_loads_the_three_collections_and_queues_none_of_their_refusals():
    from pathlib import Path
    from unittest.mock import patch
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
    os.environ.setdefault("DB_NAME", "smoke_test")
    os.environ.setdefault("JWT_SECRET", "smoke_test_secret")
    os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")
    from fastapi.testclient import TestClient
    from openpyxl import load_workbook
    import server
    import test_a_takeoff_line_is_one_the_gate_binds as T5

    asked, queued = [], []

    async def _user():
        return {"_id": "u1", "id": "u1", "role": "admin", "company_id": "co_a",
                "account_status": "approved", "full_name": "Test", "assigned_projects": []}

    async def _queue(company_id, project_id, **line):
        queued.append(line)
        return True

    async def _glyphs(pid, subject, *, everything=False):
        return T5._world()

    async def _areas(pid):
        return T5.AREAS

    async def _sources(pid, fids):
        asked.append(set(fids))
        return T5.SOURCES

    async def _none(pid):
        return []

    await_rows = {"plan_walls": [wall("w1", "P2", 10.0), wall("w2", None, 5.0, status="untyped")],
                  "plan_stacks": [stack("S-2")],
                  "plan_structural": [member("post", attrs={"size": "(2) 6J18"})]}

    async def _settings_in(pid):
        return {"plan_settings": {"floor_to_floor_in": 120.0, "confirmed_by": "Roy", "confirmed_at": "2026-12-14T00:00:00+00:00"}, "level_table_in": [], "schedules": []}

    async def _rows(pid, collection):
        return await_rows[collection]

    server.app.dependency_overrides[server.get_current_user] = _user
    try:
        with patch.object(server, "db", T5._Db(T5.PROJECT)), \
                patch.object(server, "_glyph_evidence", _glyphs), \
                patch.object(server, "_area_evidence", _areas), \
                patch.object(server, "_plan_file_sources", _sources), \
                patch.object(server, "_legend_count_evidence", _none), \
                patch.object(server, "_light_fixture_evidence", _none), \
                patch.object(server, "_plumbing_evidence", _no_plumbing), \
                patch.object(server, "_takeoff_pass_rows", _rows), \
                patch.object(server, "_takeoff_settings_inputs", _settings_in), \
                patch.object(server, "_review_queue_takeoff", _queue):
            resp = TestClient(server.app).get("/api/projects/proj1/takeoff.xlsx")
    finally:
        server.app.dependency_overrides.pop(server.get_current_user, None)
    assert resp.status_code == 200
    wb = load_workbook(io.BytesIO(resp.content))
    assert {X.details("Walls"), X.details("Plumbing stacks"), X.details("Structure")} <= set(wb.sheetnames)
    assert any(str(c.value).startswith("Gross") for c in wb[X.details("Walls")]["C"])
    assert not [q for q in queued if q.get("trade") in (T.WALLS, T.STACKS, T.STRUCTURE)]
    direct = X.build(T5._world(), T5.AREAS, T5.SOURCES, [], light_rows=[],
                     wall_rows=await_rows["plan_walls"], stack_rows=await_rows["plan_stacks"],
                     structure_rows=await_rows["plan_structural"],
                     plan_settings={"floor_to_floor_in": 120.0, "confirmed_by": "Roy",
                                    "confirmed_at": "2026-12-14T00:00:00+00:00"})
    assert not any(str(c.value).startswith("Gross SF") for c in wb[X.details("Walls")]["C"])   # a height makes no SF line
    dwb = load_workbook(io.BytesIO(X.write(direct, project_name="x")))
    for n in ("Walls", "Plumbing stacks", "Structure", "Totals by drawing set", "Wall openings"):
        got = [r for r in wb[X.details(n)].iter_rows(min_row=4, values_only=True)]
        want = [r for r in dwb[X.details(n)].iter_rows(min_row=4, values_only=True)]
        assert got == want, n
    assert "f1" in set().union(*asked), "the files the new rows cite are looked up for their set names"


def test_an_unmatched_symbol_touching_a_typed_run_is_said_on_its_net_line():
    w = wall("w1", "W1", 20.0)
    d1 = opening("D1", [250.0, 100.0, 340.0, 190.0], family="EXTERIOR DOOR SCHEDULE")   # lies on no doorway
    r = T.build(wall_rows=[w], opening_rows=[d1])
    net = by(r.lines, "Net")[0]
    assert net.qty == 20.0 and "D1 door x1" in net.note and "already outside the measured length" in net.note
    assert "sidelight" in net.note and not r.openings[0].matched


def test_the_route_and_a_direct_build_give_the_same_lines_from_the_same_rows():
    """No rule lives outside the rows: build() takes no side input."""
    import inspect
    assert "audits" not in inspect.signature(X.build).parameters
    rows = dict(wall_rows=[wall("w1", "P2", 10.0)], stack_rows=[stack("S-2")],
                structure_rows=[member("post", attrs={"size": "(2) 6J18"})])
    a, b = X.build([], **rows), X.build([], **rows)
    assert a.trades.lines == b.trades.lines and a.trades.refused == b.trades.refused


# ── square feet: only from a floor-to-floor a person confirmed ─────────────

HEIGHT = {"inches": 120.0, "by": "Roy", "at": "2026-12-14"}
LABEL = "floor-to-floor height 10'-0\" confirmed by Roy, 2026-12-14; not a clear ceiling height"


def _door_world():
    pieces = [[100.0, 100.0, 244.0, 116.0], [298.0, 100.0, 514.0, 116.0]]
    return wall("w1", "P2", 27.0, opening=3.0, pieces=pieces), opening("B", [244.0, 100.0, 298.0, 160.0])


def test_with_no_height_set_the_lines_are_linear_feet_only_and_square_feet_are_refused():
    w, d = _door_world()
    r = T.build(wall_rows=[w], opening_rows=[d])
    assert {l.unit for l in r.lines} == {"LF"}
    assert {x.reason for x in r.refused if x.unit == "SF"} == {T.SF_REFUSED}


def test_a_confirmed_height_makes_no_square_feet_the_lines_are_refused_with_the_reason():
    """Roy 2026-12-15: wall SF never comes from the floor-to-floor. Replaces the old test that
    pinned Gross 300 / Net 279 SF at status CONFIRMED from 10 ft."""
    w, d = _door_world()
    sizes = [{"payload": {"name": "INTERIOR DOOR SCHEDULE", "columns": [], "rows": [["B  3'-0\" X 7'-0\" 20 MIN"]]}}]
    r = T.build(wall_rows=[w], opening_rows=[d], height=HEIGHT, level_table_in=[120.0, 120.0], schedules=sizes)
    assert not [l for l in r.lines if l.unit == "SF" or l.status == T.CONFIRMED]
    ref = [x for x in r.refused if x.unit == "SF"]
    assert sorted(x.basis for x in ref) == ["Gross SF (framing, plus headers)", "Net SF (sheetrock)"]
    for x in ref:
        assert x.status == T.REFUSED and x.qty is None and x.reason == T.SF_REFUSED
        assert "ceiling height on the drawings, which is not read yet" in x.reason
    assert by(r.lines, "Gross LF")[0].qty == 30.0 and by(r.lines, "Net LF")[0].qty == 27.0   # LF unchanged


def test_floor_to_floor_120_gives_zero_confirmed_wall_sf_lines_and_the_refusal_reason():
    """THE CONTROL: floor_to_floor_in = 120 through the real takeoff export. Fails on the old code
    (it made CONFIRMED Gross/Net SF lines), passes now."""
    w, d = _door_world()
    for settings in ({"floor_to_floor_in": 120.0, "confirmed_by": "Roy", "confirmed_at": "2026-12-15T00:00:00+00:00"},
                     None):
        tk = X.build([d], wall_rows=[w], plan_settings=settings, level_table_in=[120.0])
        assert not [l for l in tk.trades.lines if l.unit == "SF"]
        assert not [l for l in tk.trades.lines if l.status == T.CONFIRMED]
        sf = [l for l in tk.trades.refused if l.unit == "SF"]
        assert sf and all(l.reason.startswith("Square feet not given: the wall height comes from the ceiling "
                                              "height on the drawings, which is not read yet") for l in sf)


def test_a_disagreeing_level_table_changes_nothing_no_square_feet_either_way():
    w, d = _door_world()
    r = T.build(wall_rows=[w], opening_rows=[d], height=HEIGHT, level_table_in=[120.0, 114.0])
    assert not [l for l in r.lines if l.unit == "SF"]
    assert {x.reason for x in r.refused if x.unit == "SF"} == {T.SF_REFUSED}


def test_an_elevation_style_schedule_gives_no_sizes_the_pair_is_never_guessed():
    panel = {"payload": {"name": "WINDOW SCHEDULE", "columns": [{"header": "W2 NUMBER"}],
                         "rows": [["FRAMES AND ROUGH OPENINGS 4'-0\" \"0-'5 \"6-'2 FINISHED FLOOR"]]}}
    assert T.opening_sizes([panel]) == {}
    assert T.opening_sizes([{"payload": {"columns": [], "rows": [["W2 4'-0\" X 5'-0\" QTY. 2"]]}}]) == {"W2": (48.0, 60.0)}


def test_the_workbook_with_a_height_has_no_formula_errors_and_no_square_feet():
    from openpyxl import load_workbook
    w, d = _door_world()
    tk = X.build([], wall_rows=[w], plan_settings={"floor_to_floor_in": 120.0, "confirmed_by": "Roy",
                                                  "confirmed_at": "2026-12-14T10:00:00+00:00"})
    wb = load_workbook(io.BytesIO(X.write(tk, project_name="x")))
    cells = [c.value for ws in wb for row in ws.iter_rows() for c in row if isinstance(c.value, str)]
    assert not [c for c in cells if c.startswith("=") or c in ("#REF!", "#VALUE!", "#DIV/0!", "#NAME?")]
    assert not [c for c in wb[X.details("Walls")]["C"] if str(c.value).startswith(("Gross SF", "Net SF"))]
    assert any(T.SF_REFUSED in c for c in cells)
    assert not any("Operator-confirmed height" in c for c in cells)


# ── the setting ───────────────────────────────────────────────────────────

def test_the_setting_validates_keeps_history_and_clears():
    from lib import plan_project_settings as S
    a = S.apply_floor_to_floor(None, 120, by="Roy", at="2026-12-14T00:00:00+00:00")
    assert a["floor_to_floor_in"] == 120.0 and a["confirmed_by"] == "Roy" and a["history"] == []
    b = S.apply_floor_to_floor(a, 126, by="Sam", at="2026-12-15T00:00:00+00:00")
    assert b["floor_to_floor_in"] == 126.0 and b["history"][0]["floor_to_floor_in"] == 120.0
    assert b["history"][0]["confirmed_by"] == "Roy" and b["history"][0]["replaced_by"] == "Sam"
    c = S.apply_floor_to_floor(b, None, by="Sam", at="2026-12-16T00:00:00+00:00")
    assert c["floor_to_floor_in"] is None and c["confirmed_by"] is None and len(c["history"]) == 2
    assert S.for_takeoff(c) is None and S.for_takeoff(b)["inches"] == 126.0
    for bad in (10, 5000, True, "120", float("nan")):
        try:
            S.validate_floor_to_floor(bad)
        except ValueError:
            continue
        raise AssertionError(bad)
    assert S.feet_inches(120) == "10'-0\""


def _settings_client(user, store):
    from pathlib import Path
    from unittest.mock import patch
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
    os.environ.setdefault("DB_NAME", "smoke_test")
    os.environ.setdefault("JWT_SECRET", "smoke_test_secret")
    os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")
    from fastapi.testclient import TestClient
    import server

    class _Projects:
        async def find_one(self, q, proj=None):
            return {"plan_settings": store["doc"]} if store.get("doc") else {}

        async def update_one(self, q, upd):
            store["doc"] = upd["$set"]["plan_settings"]

    class _Db:
        projects = _Projects()

    async def _user():
        return user

    async def _access(project_id):
        if project_id != "p1":
            raise server.HTTPException(status_code=404, detail="no")
        return {}

    server.app.dependency_overrides[server.get_current_user] = _user
    server.app.dependency_overrides[server.require_project_access] = _access
    return server, TestClient(server.app), patch.object(server, "db", _Db())


def test_the_setting_routes_put_get_history_and_guards():
    user = {"_id": "u1", "id": "u1", "role": "admin", "company_id": "co_a", "account_status": "approved",
            "full_name": "Roy Test", "assigned_projects": []}
    store = {}
    server, client, dbp = _settings_client(user, store)
    try:
        with dbp:
            r = client.get("/api/projects/p1/plan-settings")
            assert r.status_code == 200 and r.json()["floor_to_floor_in"] is None
            r = client.put("/api/projects/p1/plan-settings", json={"floor_to_floor_in": 120})
            assert r.status_code == 200, r.text
            j = r.json()
            assert j["floor_to_floor_in"] == 120.0 and j["confirmed_by"] == "Roy Test" and j["confirmed_at"]
            r = client.put("/api/projects/p1/plan-settings", json={"floor_to_floor_in": 126})
            assert r.json()["history"][0]["floor_to_floor_in"] == 120.0
            assert client.put("/api/projects/p1/plan-settings", json={"floor_to_floor_in": 3}).status_code == 422
            assert client.put("/api/projects/p1/plan-settings", json={"floor_to_floor_in": 9000}).status_code == 422
            assert client.get("/api/projects/p1/plan-settings").json()["floor_to_floor_in"] == 126.0
            assert client.put("/api/projects/other/plan-settings", json={"floor_to_floor_in": 120}).status_code == 404
            user["account_status"] = "pending"          # require_approved is in front of the PUT
            assert client.put("/api/projects/p1/plan-settings", json={"floor_to_floor_in": 120}).status_code == 403
            user["account_status"] = "approved"
            user["role"] = "cp"                          # same admin gate as takeoff.xlsx
            assert client.put("/api/projects/p1/plan-settings", json={"floor_to_floor_in": 120}).status_code == 403
    finally:
        server.app.dependency_overrides.clear()


# ── a gross line says "plus headers" only when no opening at those runs is unmatched ──

def _stair_world():
    w = wall("w1", "P1", 20.0)                                      # runs 100..460 pt; doorway never bridged
    f1 = opening("A", [200.0, 90.0, 254.0, 150.0])                  # a door symbol on the run, no gap
    f2 = opening("A", [300.0, 90.0, 354.0, 150.0])
    return w, f1, f2


def test_a_gross_line_with_an_unmatched_door_is_not_called_plus_headers_and_names_it():
    w, f1, f2 = _stair_world()
    r = T.build(wall_rows=[w], opening_rows=[f1, f2], height=HEIGHT)
    g = [l for l in r.lines if l.basis.startswith("Gross LF")][0]
    assert g.basis == "Gross LF (measured wall runs)" and "plus headers" not in g.basis
    assert "header span NOT in this figure for: A door x2" in g.note
    assert not [l for l in r.lines if l.unit == "SF"]                # no SF to carry the header wording
    tot = [t for t in r.totals if t.basis.startswith("Gross LF")][0]
    assert "A door x2" in tot.missing and "P1" in tot.missing


def test_a_gross_line_with_every_opening_matched_keeps_plus_headers():
    pieces = [[100.0, 100.0, 244.0, 116.0], [298.0, 100.0, 514.0, 116.0]]
    w = wall("w1", "P2", 27.0, opening=3.0, pieces=pieces)
    d = opening("B", [244.0, 100.0, 298.0, 160.0])
    r = T.build(wall_rows=[w], opening_rows=[d])
    assert by(r.lines, "Gross")[0].basis == "Gross LF (framing, plus headers)"
    assert "1 matched, 0 not matched" in by(r.lines, "Openings matched")[0].note


def test_openings_matched_zero_says_how_many_were_not_matched_and_which():
    w, f1, f2 = _stair_world()
    r = T.build(wall_rows=[w], opening_rows=[f1, f2])
    m = by(r.lines, "Openings matched")[0]
    assert m.qty == 0.0 and "0 matched, 2 not matched (A door x2)" in m.note


def test_outside_the_measured_length_is_not_worded_as_a_net_that_is_too_high():
    w, f1, f2 = _stair_world()
    net = by(T.build(wall_rows=[w], opening_rows=[f1, f2]).lines, "Net")[0]
    assert "already outside the measured length, nothing to deduct" in net.note
    assert "touch this wall" not in net.note
    # a bridged doorway whose symbol does not fit is the old wording: it IS inside the length
    pieces = [[100.0, 100.0, 244.0, 116.0], [298.0, 100.0, 514.0, 116.0]]
    w2 = wall("w2", "P2", 27.0, opening=3.0, pieces=pieces)
    wide = opening("D2", [230.0, 100.0, 330.0, 160.0])
    n2 = by(T.build(wall_rows=[w2], opening_rows=[wide]).lines, "Net")[0]
    assert "lie inside the measured length and are NOT deducted" in n2.note


def test_a_door_in_a_gap_between_two_runs_of_one_type_counts_as_a_header_span_only_when_as_wide():
    a = wall("a", "P3", 8.0, pieces=[[100.0, 100.0, 244.0, 116.0]], ordinal=0)             # 100..244 pt
    b = wall("b", "P3", 12.0, pieces=[[298.0, 100.0, 514.0, 116.0]], ordinal=1)            # gap 54 pt = 3 ft
    door = opening("F", [244.0, 100.0, 298.0, 160.0])
    r = T.build(wall_rows=[a, b], opening_rows=[door])
    g = by(r.lines, "Gross")[0]
    assert g.qty == 23.0 and g.basis == "Gross LF (framing, plus headers)"      # 8 + 12 + the 3 ft header
    assert by(r.lines, "Openings matched")[0].qty == 3.0 and by(r.lines, "Net")[0].qty == 20.0
    assert r.openings[0].matched
    wide = opening("F", [230.0, 100.0, 330.0, 160.0])                           # 5.6 ft symbol on a 3 ft gap
    r2 = T.build(wall_rows=[a, b], opening_rows=[wide])
    assert by(r2.lines, "Gross")[0].qty == 20.0 and by(r2.lines, "Gross")[0].basis == "Gross LF (measured wall runs)"
    assert not r2.openings[0].matched


def test_a_door_within_the_wall_thickness_of_a_run_end_counts_as_touching_it():
    w = wall("w1", "P2", 20.0)                        # x 100..460, 16 pt thick
    g = opening("G", [470.0, 100.0, 495.0, 124.0])    # starts 10 pt past the end: a run that stops at the jamb
    far = opening("G", [500.0, 100.0, 525.0, 124.0])  # 40 pt past: more than a wall thickness
    r = T.build(wall_rows=[w], opening_rows=[g])
    gross = by(r.lines, "Gross")[0]
    assert gross.basis == "Gross LF (measured wall runs)" and "G door x1" in gross.note
    r2 = T.build(wall_rows=[w], opening_rows=[far])
    assert by(r2.lines, "Gross")[0].basis == "Gross LF (framing, plus headers)"


def test_a_door_across_a_wall_is_not_named_on_that_wall_a1_closet_g():
    """A-101.00 filed, measured: the closet G door [960,803,985,827] opens along the vertical
    closet-front partition (untyped); the horizontal P2 wall [763,787,1273,796] passes 11 pt
    from its edge and holds no door. It belongs to the partition, never to P2."""
    p2 = wall("p2", "P2", 28.33, pieces=[[763.0, 787.0, 1273.0, 796.0]], axis="h", ordinal=0)
    part = wall("pt", None, 4.9, status="untyped", pieces=[[979.0, 715.0, 985.0, 803.0]], axis="v", ordinal=1)
    g = opening("G", [959.94, 803.28, 985.02, 827.46])
    r = T.build(wall_rows=[p2, part], opening_rows=[g])
    gross = by(r.lines, "Gross", item="Wall type P2")[0]
    assert gross.basis == "Gross LF (framing, plus headers)" and "G door" not in gross.note
    assert "G door" not in by(r.lines, "Net", item="Wall type P2")[0].note
    assert T._touches([959.94, 803.28, 985.02, 827.46], [979.0, 715.0, 985.0, 803.0], "v")      # untyped partition
    assert not T._touches([959.94, 803.28, 985.02, 827.46], [763.0, 787.0, 1273.0, 796.0], "h")


def test_a_door_at_a_runs_end_and_collinear_with_it_still_touches_it():
    w = wall("w1", "P2", 20.0)                        # x 100..460, y 100..116
    assert T._touches([470.0, 100.0, 495.0, 124.0], [100.0, 100.0, 460.0, 116.0], "h")
    assert not T._touches([470.0, 140.0, 495.0, 170.0], [100.0, 100.0, 460.0, 116.0], "h")   # beside, not on it


async def _no_plumbing(pid):
    return []


def test_a_typical_plans_walls_count_once_on_each_floor_it_names():
    row = wall("w1", "P1", 10.0)
    row["sheet_title"] = "PROPOSED 4th-6th FLOOR PLAN"
    row["payload"]["typical_levels"] = ["4", "5", "6"]
    got = T.wall_lines([row], [], {})
    lines = by(got.lines, "Gross LF")
    assert [ln.level for ln in lines] == [f"{n}TH FLOOR (typical floor plan)" for n in (4, 5, 6)]
    assert all(ln.qty == 10.0 and "typical floor" in ln.note for ln in lines)
    total = [t for t in got.totals if t.basis.startswith("Gross LF")]
    assert len(total) == 1 and total[0].qty == 30.0
    from lib.plan_deck_height import floor_token_of
    assert [floor_token_of(ln.level) for ln in lines] == ["FLOOR_4", "FLOOR_5", "FLOOR_6"]
