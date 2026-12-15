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
    walls = [p2, p2b, TS.wall("w2", None, 5.0, status="untyped")]
    recs = list(T5._world()) + [TS.opening("B", [244.0, 100.0, 298.0, 160.0])]
    return X.build(recs, T5.AREAS, T5.SOURCES, [], light_rows=[], wall_rows=walls,
                   stack_rows=[TS.stack("S-2"), TS.stack("S-2", track="post_co"), TS.stack("V-1", findings=["x"])],
                   structure_rows=[TS.member("post", attrs={"size": "(2) 6J18"}),
                                   TS.member("post", attrs={"size": "(2) 6J18"}, track="post_co")],
                   plan_settings=HEIGHT if with_height else None)


def _wb(t, **kw):
    return load_workbook(io.BytesIO(X.write(t, project_name="588 Boyland", generated="2026-12-15", **kw)))


def _plain_numbers(ws):
    """(trade, what, qty) of every data row of the first sheet."""
    out = []
    for r in ws.iter_rows(values_only=True):
        if isinstance(r[2], (int, float)) and r[0] and r[1]:
            out.append((r[0], r[1], r[2]))
    return out


def compare_with_old(wb):
    """Every quantity on the plain sheet is one the detailed sheets carry, per trade, and the
    detailed sheets carry no quantity the plain sheet lacks (the totals' parts aside).
    Returns the list of differences (empty when identical)."""
    plain = _plain_numbers(wb[X.PLAIN_SHEET])
    old = {}
    for trade, name in PL.TRADE_NAME.items():
        if trade in ("Walls", "Plumbing stacks", "Structure"):
            continue
        ws = wb[X.details(trade)]
        old[name] = sorted(float(r[4]) for r in ws.iter_rows(min_row=5, values_only=True)
                           if isinstance(r[4], (int, float)))
    totals = sorted(float(r[4]) for r in wb[X.details(X.TOTALS_SHEET)].iter_rows(min_row=5, values_only=True)
                    if isinstance(r[4], (int, float)))
    diffs = []
    for name, qs in old.items():
        got = sorted(float(q) for t, _w, q in plain if t == name)
        if got != qs:
            diffs.append((name, got, qs))
    got = sorted(float(q) for t, _w, q in plain
                 if t in (PL.TRADE_NAME["Walls"], PL.TRADE_NAME["Plumbing stacks"], PL.TRADE_NAME["Structure"]))
    if got != totals:
        diffs.append(("totals", got, totals))
    return diffs


def test_every_quantity_on_the_plain_sheet_equals_the_old_workbook():
    wb = _wb(_takeoff())
    assert wb.sheetnames[0] == X.PLAIN_SHEET
    assert len(_plain_numbers(wb[X.PLAIN_SHEET])) > 10
    assert compare_with_old(wb) == []


def test_the_identity_check_fails_when_a_number_is_changed_by_hand():
    wb = _wb(_takeoff())
    ws = wb[X.PLAIN_SHEET]
    for row in ws.iter_rows():
        if isinstance(row[2].value, (int, float)) and row[0].value:
            row[2].value = row[2].value + 1
            break
    diffs = compare_with_old(wb)
    assert diffs, "a hand-changed number must be seen"


def test_the_first_sheet_has_the_five_columns_the_set_and_the_floor_height():
    ws = _wb(_takeoff())[X.PLAIN_SHEET]
    rows = list(ws.iter_rows(values_only=True))
    flat = " | ".join(str(c) for r in rows[:6] for c in r if c)
    assert "588 Boyland" in flat and "2026-12-15" in flat and "10'-0\" (given by Roy, 2026-12-14)" in flat
    assert "Latest drawings" in flat and "City-filed drawings" in flat
    assert ["Trade", "What", "How much", "Unit", "Checked against drawings?"] in [list(r[:5]) for r in rows]
    units = {r[3] for r in rows if isinstance(r[2], (int, float))}
    assert units <= {"each", "LF", "SF"}
    checks = {r[4] for r in rows if isinstance(r[2], (int, float))}
    assert "Yes" in checks and any(str(c).startswith("No - ") for c in checks)
    assert any(str(r[0]).startswith("Not checked (") for r in rows)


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
    for fn in (PL.html, PL._height_text, PL.sheet_rows, X._write_plain, C._plain_sheet):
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
    both = _plain_numbers(_wb(t)[X.PLAIN_SHEET])
    one = _plain_numbers(_wb(t, only="filed")[X.PLAIN_SHEET]) + _plain_numbers(_wb(t, only="latest")[X.PLAIN_SHEET])
    assert sorted(both) == sorted(one)


def test_floor_area_lines_say_the_height_was_given_not_drawn():
    t = _takeoff()
    rows = [r for r in PL.plain(t, t.height).rows if "area" in r.what.lower() and r.trade == "Walls"]
    assert rows and all(not r.checked and "given by Roy" in r.why and "not drawn" in r.why for r in rows)
    none = PL.plain(_takeoff(False), None).rows
    assert not [r for r in none if r.unit == "SF" and r.trade == "Walls"]


def test_the_not_checked_list_is_short_and_plain():
    t = _takeoff()
    p = PL.plain(t, t.height)
    assert 0 < len(p.not_checked) < 12
    assert all(n.what and "could not" in n.what or n.what for n in p.not_checked)
    assert sum(n.count for n in p.not_checked) == len(t.refused) + len(t.trades.refused)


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
               patch.object(server, "_light_fixture_evidence", _none),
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
    assert 'filename="Levelog_what_to_order_588_Boyland_' in r.headers["content-disposition"]
    assert _route("/api/projects/proj1/takeoff.pdf?set=bogus").status_code == 422
    assert _route("/api/projects/proj1/takeoff.pdf", user_role="cp").status_code == 403
    assert _route("/api/projects/proj1/takeoff.xlsx?set=filed").status_code == 200
    wb = load_workbook(io.BytesIO(_route("/api/projects/proj1/takeoff.xlsx").content))
    assert wb.sheetnames[0] == X.PLAIN_SHEET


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
    assert "What to order" in text and "Not checked (" in text and "588 Boyland" in text
    for word in JARGON:
        assert word.lower() not in text.lower(), word
    for _t, _w, q in _plain_numbers(_wb(t)[X.PLAIN_SHEET]):
        assert (f"{q:,}" if isinstance(q, int) else f"{q:,.2f}") in text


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
