"""The plain "What to order" list (lib/plan_takeoff_plain.py): first sheet of takeoff.xlsx,
the same page as takeoff.pdf, and the first sheet of plan-clash.xlsx.

Words, order and layout only: every quantity on the plain page is one the detailed sheets of the
same file already carry. No jargon on the page."""
import io
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from openpyxl import load_workbook  # noqa: E402

from lib import plan_clash as C  # noqa: E402
from lib import plan_takeoff_export as X  # noqa: E402
from lib import plan_takeoff_plain as PL  # noqa: E402
import test_a_takeoff_line_is_one_the_gate_binds as T5  # noqa: E402
import test_takeoff_trade_sheets as TS  # noqa: E402

HEIGHT = {"floor_to_floor_in": 120.0, "confirmed_by": "Roy", "confirmed_at": "2026-12-14T00:00:00+00:00"}

#: words a contractor should never meet on the plain page
JARGON = ("Gross LF", "Net LF", "Gross SF", "Net SF", "framing", "plus headers", "sheetrock", "Verified",
          "Refused", "track", "registration", "post_co", "glyph", "basis", "anchor", "viewport", "symbol read",
          "BIM", "CAD", "emit", "payload")


def _takeoff(with_height=True):
    p2 = TS.wall("w1", "P2", 27.0, opening=3.0,
                 pieces=[[100.0, 100.0, 244.0, 116.0], [298.0, 100.0, 514.0, 116.0]])
    p2b = TS.wall("w3", "P2", 12.0, track="post_co", sheet="A-101.00", page="pg2")
    # w2: no tag reaches it, so it counts on its own line, "Walls, type not shown" (2026-12-23). w4: ambiguous between two
    # types, so it is left out and named on the red line
    walls = [p2, p2b, TS.wall("w2", None, 5.0, status="untyped"), TS.wall("w4", None, 4.0, status="ambiguous")]
    recs = list(T5._world()) + [TS.opening("B", [244.0, 100.0, 298.0, 160.0])]
    return X.build(recs, T5.AREAS, T5.SOURCES, [], light_rows=[], wall_rows=walls,
                   stack_rows=[TS.stack("S-2"), TS.stack("S-2", track="post_co"), TS.stack("V-1", findings=["x"])],
                   structure_rows=[TS.member("post", attrs={"size": "(2) 6J18"}),
                                   TS.member("post", attrs={"size": "(2) 6J18"}, track="post_co")],
                   plan_settings=HEIGHT if with_height else None)


def _wb(t, **kw):
    return load_workbook(io.BytesIO(X.write(t, project_name="588 Boyland", generated="2026-12-15", **kw)))


def _by_set(ws):
    """Rows of a plain sheet grouped under the set heading above them: {set key: [row, ...]}."""
    names = {v: k for k, v in PL.SET_NAME.items()}
    out, cur = {}, None
    for r in ws.iter_rows(values_only=True):
        if r[0] in names and all(c is None for c in r[1:]):
            cur = names[r[0]]
            out[cur] = []
        elif cur and any(c is not None for c in r):
            out[cur].append(r)
    return out


def _page1(wb):
    """{(set, item): (how many, unit, how we know)} from the first sheet."""
    out = {}
    for k, rows in _by_set(wb[X.PLAIN_SHEET]).items():
        for r in rows:
            if r[0] and r[3] and r[1] is not None or (r[0] and str(r[3] or "").startswith("Not finished")):
                out[(k, r[0])] = (r[1], r[2], r[3])
    return out


def _grid(wb):
    """{(set, item, floor): cell} and {(set, item): total} from By floor."""
    cells, totals = {}, {}
    for k, rows in _by_set(wb[X.FLOOR_SHEET]).items():
        head = [c for c in next(r for r in rows if r[0] == "Item") if c is not None]
        assert head[-1] == "Whole building"
        floors = [str(f).removeprefix("Floor ") for f in head[1:-1]]
        rows = [tuple(r[:len(head)]) for r in rows]
        for r in rows:
            if r[0] == "Item":
                continue
            totals[(k, r[0])] = r[-1]
            for f, v in zip(floors, r[1:-1]):
                if v is not None:
                    cells[(k, r[0], f)] = v
    return cells, totals


def _old_rows(wb):
    """The old workbook's rows for the counted trades: (set, name, scope, floor, qty)."""
    out = []
    for trade in ("Doors & windows", "Equipment", "Roof drains", "Areas"):
        for r in wb[X.details(trade)].iter_rows(min_row=5, values_only=True):
            if isinstance(r[4], (int, float)):
                out.append((PL.which_set(r[6]), PL.item_name(r[0], r[1]), r[2], PL.floor_key(r[3] or ""), float(r[4])))
    return out


def compare_with_old(wb):
    """The identity. Page 1: each item's number is the sum of the old floor rows (and equals the
    old building row where there was one); walls, pipes and structure equal the old totals sheet.
    Page 2: every cell is the old row for that floor, and every row adds up to page 1.
    Returns the differences (empty when identical)."""
    page1 = _page1(wb)
    cells, totals = _grid(wb)
    diffs = []
    old = _old_rows(wb)
    names = {(k, n) for k, n, *_ in old}
    for k, n in sorted(names):
        floors = [(f, q) for kk, nn, sc, f, q in old if (kk, nn) == (k, n) and sc == "Floor"]
        bldg = [q for kk, nn, sc, f, q in old if (kk, nn) == (k, n) and sc != "Floor"]
        want = sum(q for _f, q in floors) if floors else sum(bldg)
        if floors and bldg and abs(sum(bldg) - want) > 1e-9:
            if "disagree" not in str(page1.get((k, n), (0, 0, ""))[2]):
                diffs.append(("a disagreement was not shown", k, n))
            continue
        got = page1.get((k, n), (None,))[0]
        if got is None or abs(float(got) - want) > 1e-9:
            diffs.append(("page 1", k, n, got, want))
        per_floor = {}
        for f, q in floors:
            per_floor[f] = per_floor.get(f, 0.0) + q
        for f, q in per_floor.items():
            if cells.get((k, n, f)) is None or abs(float(cells[(k, n, f)]) - q) > 1e-9:
                diffs.append(("grid cell", k, n, f, cells.get((k, n, f)), q))
        if floors and abs(float(totals.get((k, n), -1)) - want) > 1e-9:
            diffs.append(("grid total", k, n, totals.get((k, n)), want))
    for (k, n, f) in cells:
        if (k, n) in names and not any(kk == k and nn == n and ff == f and sc == "Floor" for kk, nn, sc, ff, _q in old):
            diffs.append(("a cell the old rows do not have", k, n, f))
    old_totals = sorted(float(r[4]) for r in wb[X.details(X.TOTALS_SHEET)].iter_rows(min_row=5, values_only=True)
                        if isinstance(r[4], (int, float)))
    heavy = [v[0] for (k, n), v in page1.items()
             if n.split(" - ")[0].startswith(("Wall type", "Pipe stack", "Posts", "Beams", "Headers", "Hold-down", "Joist", "Shear", "Bearing"))
             or " - wall " in n or n.startswith(("Pipe stack", "Posts"))]
    heavy = [h for h in heavy if h is not None]
    if heavy and not all(any(abs(float(h) - o) < 1e-9 for o in old_totals) for h in heavy):
        diffs.append(("walls/pipes/structure", sorted(heavy), old_totals))
    return diffs


def test_every_number_on_the_plain_pages_equals_the_old_workbook():
    wb = _wb(_takeoff())
    assert wb.sheetnames[:3] == [X.PLAIN_SHEET, X.FLOOR_SHEET, X.NOT_CHECKED_SHEET]
    assert wb.sheetnames[3].startswith(X.DETAILS)
    assert len(_page1(wb)) > 10 and len(_grid(wb)[0]) > 4
    assert compare_with_old(wb) == []


def test_the_identity_check_fails_when_a_number_is_changed_by_hand():
    """CONTROL: a hand-changed page-1 number, and separately a hand-changed grid cell, are each seen."""
    wb = _wb(_takeoff())
    for r in wb[X.PLAIN_SHEET].iter_rows():
        if isinstance(r[1].value, (int, float)) and r[0].value:
            r[1].value += 1
            break
    assert any(d[0] == "page 1" for d in compare_with_old(wb))
    wb = _wb(_takeoff())
    for r in wb[X.FLOOR_SHEET].iter_rows(min_row=4):
        if isinstance(r[1].value, (int, float)):
            r[1].value += 1
            break
    assert any(d[0] == "grid cell" for d in compare_with_old(wb))


def test_one_row_per_item_and_a_total_row_is_never_printed_with_the_floors():
    t = _takeoff()
    p = PL.plain(t, t.height)
    keys = [(r.set_key, r.what) for r in p.rows]
    assert len(keys) == len(set(keys))
    for r in p.rows:
        if r.floors and r.qty is not None:        # a row with a refused floor has no building number at all
            assert abs(sum(q for _f, q in r.floors) - r.qty) < 1e-9
    ws = _wb(t)[X.PLAIN_SHEET]
    assert not any(str(c).lower() in ("building", "total") for r in ws.iter_rows(values_only=True) for c in r)


def test_a_building_total_that_disagrees_with_its_floors_is_not_checked_and_prints_no_number():
    t = _takeoff()
    bad = [l._replace(qty=l.qty + 5) if (l.scope == "Building" and l.tag == "PTAC-1") else l for l in t.lines]
    assert bad != list(t.lines)
    p = PL.plain(t._replace(lines=bad), t.height)
    ptac = [r for r in p.rows if r.what == "PTAC-1 room AC unit"]
    assert ptac and all(r.qty is None and not r.checked and r.why == "Not checked – floors and total disagree" for r in ptac)
    assert not any(r.what == "PTAC-1 room AC unit" for r in [x for x in p.rows if x.floors])


def test_the_first_sheet_has_four_columns_the_set_and_no_floor_height_line():
    wb = _wb(_takeoff())
    rows = list(wb[X.PLAIN_SHEET].iter_rows(values_only=True))
    flat = " | ".join(str(c) for r in rows[:5] for c in r if c)
    assert "588 Boyland" in flat and "2026-12-15" in flat
    assert "Floor height" not in flat and "given by" not in flat and "passed in" not in flat
    assert "Latest drawings" in flat and "City-filed drawings" in flat
    assert ["Item", "How many", "Unit", "How we know"] in [list(r[:4]) for r in rows]
    units = {r[2] for r in rows if isinstance(r[1], (int, float))}
    assert units <= {"each", "feet", "sq ft"}          # written out; the stored unit stays LF / SF
    checks = {r[3] for r in rows if isinstance(r[1], (int, float))}
    assert "Read from the drawings" in checks
    assert any(str(r[0]).startswith("Not in these totals") for r in rows)
    assert sum(1 for r in rows if r[0] and str(r[0]).startswith("Counts are for the whole building")) == 1
    assert not any("floor height" in str(c).lower() for r in rows for c in r if c)


def test_the_not_checked_sheet_lists_each_group_once_with_a_short_reason():
    t = _takeoff()
    ws = _wb(t)[X.NOT_CHECKED_SHEET]
    rows = [r for r in ws.iter_rows(values_only=True)]
    assert rows[0][0].startswith("Not checked (") and rows[1][0].startswith("These are NOT in the numbers") and rows[2][:4] == ("Drawings", "Trade", "How many", "Why")
    body = [r for r in rows[3:] if r[0]]
    sf = [l for l in t.trades.refused if PL.is_sf_refusal(l.reason)]
    assert sf and body and sum(r[2] or 0 for r in body) == len(t.refused) + len(t.trades.refused) - len(sf)
    assert any(str(r[3]).startswith("Wall square feet: not given – the ceiling height is not on the drawings (") for r in body)
    assert all(len(str(r[3])) < 120 for r in body)


def test_no_jargon_on_the_first_sheet_or_in_the_page_the_pdf_is_made_from():
    t = _takeoff()
    ws = _wb(t)[X.PLAIN_SHEET]
    text = " ".join(str(c) for r in ws.iter_rows(values_only=True) for c in r if c)
    page = PL.html(PL.plain(t, t.height), project_name="588 Boyland", generated="2026-12-15")
    body = re.sub(r"<style>.*?</style>", " ", page, flags=re.S)       # CSS words are not on the page
    body = re.sub(r"<[^>]+>", " ", body)
    for word in JARGON:
        assert word.lower() not in text.lower(), (word, "xlsx")
        assert word.lower() not in body.lower(), (word, "pdf page")


def test_the_code_that_writes_the_page_and_the_reasons_names_no_jargon():
    """Comments and docstrings are stripped first (source_text.strip_python): only code that can
    print is read. The translation tables name the OLD words as keys, so they are not scanned."""
    import inspect
    from source_text import strip_python
    for fn in (PL.html, X._write_plain, C._plain_sheet):
        code = strip_python(inspect.getsource(fn))
        for word in ("Verified", "Refused", "registration", "post_co", "glyph", "framing", "plus headers", "basis"):
            assert word not in code, (fn.__name__, word)


def test_one_file_per_drawing_set_never_added_together():
    t = _takeoff()
    for which, other in (("filed", "Latest drawings"), ("latest", "City-filed drawings")):
        wb = _wb(t, only=which)
        text = " ".join(str(c) for ws in wb for r in ws.iter_rows(values_only=True) for c in r if c)
        assert other not in text
        for ws in wb:                        # no row of the other set on any sheet
            for r in ws.iter_rows(values_only=True):
                s = " ".join(str(c) for c in r if c)
                assert ("owner's set" not in s) if which == "filed" else ("the filed set" not in s.replace("structure per the filed set", "")), (ws.title, s)
    both = _page1(_wb(t))
    one = {**_page1(_wb(t, only="filed")), **_page1(_wb(t, only="latest"))}
    assert both == one


def test_wall_square_feet_are_never_a_number_and_never_from_the_floor_height():
    t = _takeoff()
    rows = [r for r in PL.plain(t, t.height).rows if r.unit == "SF" and r.trade == "Walls"]
    assert len(rows) == len({r.set_key for r in rows}) and all(
        r.what == "Wall square feet" and r.qty is None for r in rows) and rows[0].why.startswith("Not given – the ceiling height is not on the drawings (")   # one row, no number
    # and if one ever does, it is shown only as not checked, with no number and no floor cells
    bad = t.trades.lines[0]._replace(basis="Gross SF (floor height x run)", unit="SF", qty=99.0)
    t2 = t._replace(trades=t.trades._replace(lines=list(t.trades.lines) + [bad]))
    rows = [r for r in PL.plain(t2, t.height).rows if r.unit == "SF" and r.trade == "Walls"]
    assert rows and all(r.qty is None and not r.checked and r.floors == ()
                        and r.why.startswith(PL.WALL_HEIGHT_WHY + " (") for r in rows)
    wb = _wb(t)
    assert not [k for k in _grid(wb)[0] if "Wall area" in k[1]]
    text = " ".join(str(c) for ws in (wb[X.PLAIN_SHEET], wb[X.FLOOR_SHEET]) for r in ws.iter_rows(values_only=True) for c in r if c)
    assert "Roy" not in text and "99" not in text


def test_the_not_checked_list_is_short_and_plain():
    t = _takeoff()
    p = PL.plain(t, t.height)
    assert 0 < len(p.not_checked) < 12
    sf = [l for l in t.trades.refused if PL.is_sf_refusal(l.reason)]
    assert sum(n.count for n in p.not_checked if n.kind == "gap") == len(t.refused) + len(t.trades.refused) - len(sf)


# ── the route ─────────────────────────────────────────────────────────────

def _route(path, user_role="admin", stub=True):
    from unittest.mock import patch
    os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
    os.environ.setdefault("DB_NAME", "smoke_test")
    os.environ.setdefault("JWT_SECRET", "smoke_test_secret")
    os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")
    from fastapi.testclient import TestClient
    import server

    async def _user():
        return {"_id": "u1", "id": "u1", "role": user_role, "company_id": "co_a",
                "account_status": "approved", "full_name": "Test", "assigned_projects": []}

    async def _queue(company_id, project_id, **line):
        return True

    async def _glyphs(pid, subject, *, everything=False):
        return T5._world()

    async def _areas(pid):
        return T5.AREAS

    async def _sources(pid, fids):
        return T5.SOURCES

    async def _none(pid):
        return []

    rows = {"plan_walls": [TS.wall("w1", "P2", 10.0)], "plan_stacks": [TS.stack("S-2")],
            "plan_structural": [TS.member("post", attrs={"size": "(2) 6J18"})]}

    async def _rows(pid, collection):
        return rows[collection]

    async def _settings(pid):
        return {"plan_settings": HEIGHT, "level_table_in": [], "schedules": []}

    class _Html:
        def __init__(self, string=None, **kw):
            self.string = string

        def write_pdf(self):
            return b"%PDF-1.7 stub " + self.string.encode("utf-8")[:40]

    import types
    fake = types.ModuleType("weasyprint")
    fake.HTML = _Html
    server.app.dependency_overrides[server.get_current_user] = _user
    try:
        ctx = [patch.object(server, "db", T5._Db(T5.PROJECT)), patch.object(server, "_glyph_evidence", _glyphs),
               patch.object(server, "_area_evidence", _areas), patch.object(server, "_plan_file_sources", _sources),
               patch.object(server, "_legend_count_evidence", _none),
               patch.object(server, "_light_fixture_evidence", _none), patch.object(server, "_plumbing_evidence", _no_plumbing),
               patch.object(server, "_takeoff_pass_rows", _rows),
               patch.object(server, "_takeoff_settings_inputs", _settings),
               patch.object(server, "_review_queue_takeoff", _queue)]
        if stub:
            ctx.append(patch.dict(sys.modules, {"weasyprint": fake}))
        for c in ctx:
            c.__enter__()
        try:
            return TestClient(server.app).get(path)
        finally:
            for c in reversed(ctx):
                c.__exit__(None, None, None)
    finally:
        server.app.dependency_overrides.pop(server.get_current_user, None)


def test_the_pdf_route_serves_a_pdf_with_the_same_gate_as_the_workbook():
    r = _route("/api/projects/proj1/takeoff.pdf")
    assert r.status_code == 200, r.text[:300]
    assert r.headers["content-type"] == "application/pdf" and r.content.startswith(b"%PDF")
    assert 'filename="588 Boyland - Takeoff - ' in r.headers["content-disposition"]
    assert _route("/api/projects/proj1/takeoff.pdf?set=bogus").status_code == 422
    assert _route("/api/projects/proj1/takeoff.pdf", user_role="cp").status_code == 403
    assert _route("/api/projects/proj1/takeoff.xlsx?set=filed").status_code == 200
    wb = load_workbook(io.BytesIO(_route("/api/projects/proj1/takeoff.xlsx").content))
    assert wb.sheetnames[:3] == [X.PLAIN_SHEET, X.FLOOR_SHEET, X.NOT_CHECKED_SHEET]


def test_a_real_pdf_has_the_words_and_the_numbers_when_weasyprint_can_run():
    import pytest
    try:
        from weasyprint import HTML
        HTML(string="<p>x</p>").write_pdf()
    except Exception:
        pytest.skip("weasyprint cannot run on this machine (no native libraries); CI renders it")
    from pypdf import PdfReader
    t = _takeoff()
    pdf = HTML(string=PL.html(PL.plain(t, t.height), project_name="588 Boyland", generated="2026-12-15")).write_pdf()
    text = " ".join(p.extract_text() for p in PdfReader(io.BytesIO(pdf)).pages)
    assert "Takeoff: what the drawings show" in text and "Not checked (" in text and "588 Boyland" in text
    for word in JARGON:
        assert word.lower() not in text.lower(), word
    for r in PL.plain(t, t.height).rows:
        if r.qty is not None:
            assert (f"{r.qty:,}" if isinstance(r.qty, int) else f"{r.qty:,.2f}") in text
    # The pin is a real count, not a wish: CI measured 3 pages, and 4 since each reason is written out ("W1, W2, W3: no tag of it could be read on
    # the floor plans, so nothing is counted for it") and a wall length that is not finished says "at least" and why. The rows are the same.
    assert len(PdfReader(io.BytesIO(pdf)).pages) <= 4


# ── the clash workbook ────────────────────────────────────────────────────

def _clash_payload():
    return {"status": "ready", "computed_at": "2026-12-14T10:00:00", "summary": {"sensitivity": ""},
            "items": [{"status": "flag", "track": "post_co", "level": "SECOND FLOOR", "where": "A-101.00 near stair",
                       "a": "Pipe CW-2", "b": "Shear wall SW 3", "overlap_in": 4.0, "residual_in": 0.5, "note": "n"},
                      {"status": C.STATUS_WITHIN, "track": "filed", "level": "FIRST FLOOR", "where": "A-100.00",
                       "a": "Pipe W-1", "b": "Braced frame", "overlap_in": 0.5, "residual_in": 0.2, "note": "n"}],
            "inconsistencies": [], "not_checked": [{"what": "roof", "why": "w", "track": None, "level": None}]}


def test_the_clash_workbook_opens_on_the_plain_list_and_keeps_its_details():
    wb = load_workbook(io.BytesIO(C.xlsx_bytes(_clash_payload(), project_name="588 Boyland", generated="2026-12-15")))
    assert wb.sheetnames == ["Problems to check", "Details - Items", "Details - Inconsistencies", "Details - Not checked"]
    rows = list(wb["Problems to check"].iter_rows(values_only=True))
    assert ["Floor", "What meets what", "Where", "What to do"] in [list(r[:4]) for r in rows]
    acts = [r[3] for r in rows if r[3] in (C.ACTION_ENGINEER, C.ACTION_SITE)]
    assert sorted(acts) == sorted([C.ACTION_ENGINEER, C.ACTION_SITE])
    assert ["SECOND FLOOR", "Pipe CW-2 meets Shear wall SW 3", "A-101.00 near stair", "Ask the engineer"] in [list(r[:4]) for r in rows]
    text = " ".join(str(c) for r in rows for c in r if c)
    for word in ("flag for engineer review", "residual", "track", "post_co", "within drawing tolerance"):
        assert word.lower() not in text.lower(), word
    ov = [r for r in wb["Details - Items"].iter_rows(min_row=6, values_only=True) if r[0]]
    assert ov and ov[0][6] == 4.0                                   # the numbers stay on the detail sheet


def test_the_engineers_labels_get_the_plain_kind_in_front():
    assert C.plain_label("SW 3 braced frame") == "Braced frame SW 3"
    assert C.plain_label("SW 3 braced frame hold-down zone (end posts)") == "Braced frame SW 3 (end posts: hold-down zone)"
    assert C.plain_label("P-201.00 sanitary pipe") == "Sanitary pipe (drawing P-201.00)"
    assert C.plain_label("P-204.00 stacks") == "Pipe stacks (drawing P-204.00)"
    assert C.plain_label("Pipe CW-2") == "Pipe CW-2"          # kind unknown: left as it is


def _red_lines_by_trade(ws):
    """{(set, trade): N} read from the sheet: each line sits under its trade heading."""
    names = {v: k for k, v in PL.SET_NAME.items()}
    out, cur_set, cur_trade = {}, None, None
    for r in ws.iter_rows(values_only=True):
        a = r[0]
        if a in names:
            cur_set = names[a]
        elif a and all(c is None for c in r[1:]) and not str(a).startswith(("Not in these totals", "Counts are")):
            cur_trade = str(a).replace(" (typed walls only)", "")
        elif a and str(a).startswith("Not in these totals: "):
            out[(cur_set, cur_trade)] = sum(int(m) for m in re.findall(r"(?:^|; |: )(\d+) [a-z]", a))
    return out


def test_every_trade_with_unchecked_items_says_so_under_its_heading_with_the_same_count():
    """Page 1 must not under-count silently: N not-checked items means N is on the red line."""
    t = _takeoff()
    p = PL.plain(t, t.height)
    want = {}
    for n in p.not_checked:
        if n.kind == "gap":
            want[(n.set_key, n.trade)] = want.get((n.set_key, n.trade), 0) + n.count
    assert want and any(tr == "Walls" for _s, tr in want)
    wb = _wb(t)
    assert _red_lines_by_trade(wb[X.PLAIN_SHEET]) == want
    html = PL.html(p, project_name="x", generated="d")
    for (k, tr), n in want.items():
        assert PL.not_in_totals(p, k, tr)[0] == n
        assert f"Not in these totals: " in html
    assert html.count("class='gap'") == len(want)
    assert "typed walls only" not in html and "<h3>Walls</h3>" in html and "How we know" in html


def test_the_red_line_check_fails_when_a_line_is_removed():
    """CONTROL: delete one red line from the sheet and the comparison is seen."""
    t = _takeoff()
    p = PL.plain(t, t.height)
    want = {}
    for n in p.not_checked:
        if n.kind == "gap":
            want[(n.set_key, n.trade)] = want.get((n.set_key, n.trade), 0) + n.count
    wb = _wb(t)
    ws = wb[X.PLAIN_SHEET]
    for r in ws.iter_rows():
        if r[0].value and str(r[0].value).startswith("Not in these totals: "):
            r[0].value = None
            break
    assert _red_lines_by_trade(ws) != want


def test_wall_square_foot_refusals_are_never_counted_as_walls_left_out_of_the_length_totals():
    t = _takeoff()
    p = PL.plain(t, t.height)
    sf = [l for l in t.trades.refused if PL.is_sf_refusal(l.reason)]
    assert sf
    gap = sum(n.count for n in p.not_checked if n.kind == "gap" and n.trade == "Walls")
    others = [l for l in t.trades.refused if l.trade == "Walls" and not PL.is_sf_refusal(l.reason)]
    assert gap == len(others)                                  # CONTROL: counting the SF refusals makes this fail
    line = PL.not_in_totals(p, "latest", "Walls")
    assert line is None or "ceiling" not in line[1] and "could not be confirmed" not in line[1]
    html = PL.html(p, project_name="x", generated="d")
    assert "Wall square feet" in html and "Not finished. The ceiling height is not on the drawings" in html


def test_no_refusal_collapses_into_the_catch_all_reason_except_what_is_unknown():
    for trade, reason in (("Walls", "no length on the row"), ("Walls", "sheet refused: x"),
                          ("Walls", "no wall type (ambiguous between two types)"),
                          ("Structure", "a wall the pass could not classify (no braced-frame or bearing-wall hatch)"),
                          ("Structure", "its shear wall SW 3 is not verified"),
                          ("Structure", "SW 3 has no row in the shear wall schedule"),
                          ("Structure", "not placed: off the sheet"),
                          ("Plumbing stacks", "no placement on the architectural plan")):
        assert PL.short_reason(trade, reason) != "it could not be confirmed from the drawings", reason


# ── a wall length built partly from measured-basis lines keeps the header warning ──

def _wall_line(level, qty, basis, sheet):
    from types import SimpleNamespace as NS
    return NS(trade="Walls", basis=basis, track="Filed set (filed)", item="Wall type W1", unit="LF",
              level=level, qty=qty, status="Verified", sheet=sheet)


def _walls_only(lines):
    from types import SimpleNamespace as NS
    return NS(lines=[], refused=[], trades=NS(lines=lines, totals=[], refused=[]))


def test_a_wall_length_with_a_measured_basis_part_says_door_headers_are_missing_in_both_outputs():
    meas, frm = "Gross LF (measured wall runs)", "Gross LF (framing, plus headers)"
    t = _walls_only([_wall_line("First floor", 64.16, meas, "A-101"),
                     _wall_line("Second floor", 270.64, frm, "A-102")])
    row = [r for r in PL.plain(t).rows if r.what == "Wall type W1 (length)"][0]
    assert row.qty == 334.8 and row.checked and row.floors                 # same number, still a confirmed length
    assert "door headers are not counted" in row.checked_text and "framer must add" in row.checked_text
    assert "(floor 1)" in row.checked_text                                 # names only the measured floor
    assert "framer must add" in PL.html(PL.plain(t), project_name="x", generated="y")   # the PDF page
    only = _walls_only([_wall_line("Second floor", 270.64, frm, "A-102")])
    r2 = [r for r in PL.plain(only).rows if r.what == "Wall type W1 (length)"][0]
    assert r2.checked and r2.checked_text == "Read from the drawings"                         # framing-only rows are unchanged


# the plain rows' numbers, captured from the fixture BEFORE the first-time-reader wording pass. One row added 2026-12-23
# by a RULE change, not a wording change: the 5 LF wall no tag reaches is now counted as "Walls, type not shown"
# ... and 2026-12-25: a length holds solid wall only (30 LF with a 3 LF door is 27, the door said in the row's name)
_QTY_BEFORE = [
    ("latest", "Type A interior door", 2), ("latest", "Type B interior door", 4), ("latest", "Type E interior door", 4),
    ("latest", "Type F interior door", 1), ("latest", "Type G interior door", 4), ("latest", "PTAC-1 room AC unit", 3),
    ("latest", "PTAC-2 room AC unit", 3), ("latest", "PTAC-3 room AC unit", 3), ("latest", "Wall type P2 (length)", 12),
    ("latest", "Wall square feet", None), ("latest", "Pipe stacks found (each numbered stack once)", 1),
    ("latest", "Pipe stack positions (every floor counted)", 1), ("latest", "Posts", 1),
    ("filed", "Type A interior door", 2), ("filed", "Type B interior door", 4), ("filed", "Type D interior door", 1),
    ("filed", "Type E interior door", 4), ("filed", "Type G interior door", 3), ("filed", "PTAC-1 room AC unit", 3),
    ("filed", "PTAC-2 room AC unit", 3), ("filed", "PTAC-3 room AC unit", 3), ("filed", "Apartment 2A net area", 482),
    ("filed", "Apartment 2C net area", 467), ("filed", "Bike room", 113), ("filed", "Walls, type not shown (length)", 5),
    # (5 ft of walls whose type is not shown may be P2 too: the same number, said to be the least, 2026-12-26)
    ("filed", "Wall type P2 (length, 3 ft of openings left out) (at least)", 27),
    ("filed", "Wall square feet", None), ("filed", "Pipe stacks found (each numbered stack once)", 1),
    ("filed", "Pipe stack positions (every floor counted)", 1), ("filed", "Posts", 1),
]


def test_the_plain_rows_have_the_same_numbers_as_before_the_wording_pass():
    t = _takeoff()
    assert [(r.set_key, r.what, r.qty) for r in PL.plain(t, t.height).rows] == _QTY_BEFORE
    assert {r.unit for r in PL.plain(t, t.height).rows} <= {"each", "LF", "SF"}     # stored units untouched


def test_the_page_writes_units_out_marks_floors_and_never_uses_text_under_10_points():
    t = _takeoff()
    h = PL.html(PL.plain(t, t.height), project_name="588 Boyland", generated="2026-12-15")
    assert "<td>feet</td>" in h and "<td>sq ft</td>" in h and "Floor 2" in h and "Whole building" in h
    assert not re.search(r"<td>(LF|SF)</td>", h)
    assert not [x for x in re.findall(r"font-size:\s*([\d.]+)pt", h) if float(x) < 10 and float(x) not in (0,)] 


def test_the_door_header_note_is_its_own_calm_box_on_the_page_and_the_sheet():
    meas, frm = "Gross LF (measured wall runs)", "Gross LF (framing, plus headers)"
    p = PL.plain(_walls_only([_wall_line("First floor", 64.16, meas, "A-101"), _wall_line("Second floor", 270.64, frm, "A-102")]))
    h = PL.html(p, project_name="x", generated="y")
    assert "class='hdrnote'" in h and "Check this line" in h and "framer must add" in h


def test_the_red_line_says_what_was_left_out_with_the_item_word():
    assert PL.left_out_words("Room areas", 2) == "2 rooms" and PL.left_out_words("Equipment", 1) == "1 line"
    assert PL.left_out_words("Something new", 3) == "3 lines"      # a left-out entry is a takeoff line, never "doors"
    t = _takeoff()
    p = PL.plain(t, t.height)
    lines = [PL.not_in_totals(p, n.set_key, n.trade)[1] for n in p.not_checked if n.kind == "gap"]
    assert any("3 lines \u2013 W1, W2, W3: no tag of it could be read on the floor plans" in l for l in lines)
    assert not any(" x " in l for l in lines)


def test_the_summary_counts_are_the_pdfs_own_numbers():
    """GET .../takeoff-summary (the Quantities card's "Ready: N items checked, M could not be checked") is counted from
    the same Plain as the PDF: its "checked" rows and its "Not checked (N)" total."""
    p = PL.plain(_takeoff(), HEIGHT)
    s = PL.summary(p)
    assert s["checked"] == sum(1 for r in p.rows if r.checked) and s["checked"] > 0
    page = PL.html(p, project_name="588 Boyland", generated="2026-12-15")
    assert f"Not checked ({s['not_checked']})" in page


def test_a_takeoff_where_everything_was_refused_says_nothing_checked():
    """Nothing placed, nothing checked: the card must not be able to say Ready."""
    empty = X.build([], [], {}, [], light_rows=[], wall_rows=[], stack_rows=[], structure_rows=[])
    assert PL.summary(PL.plain(empty, None))["checked"] == 0


async def _no_plumbing(pid):
    return []
