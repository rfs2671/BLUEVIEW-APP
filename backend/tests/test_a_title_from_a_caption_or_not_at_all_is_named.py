"""A floor named only by a drawing's caption, and a sheet whose title could not be read, are named wherever a total is: the
total is "at least". Invented sheets."""
import asyncio
import io
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "test")

from lib import plan_set_health as H  # noqa: E402
from lib import plan_takeoff_export as X  # noqa: E402
from lib import plan_takeoff_plain as P  # noqa: E402
from lib import plan_takeoff_trades as TT  # noqa: E402
from lib import plan_title_block as tb  # noqa: E402

CAPTION = "Floor name read from the drawing's caption"
UNREAD = "Title could not be read"


def pg(n, title, sources, number=None, status="single", **extra):
    return {"file_name": "set.pdf", "page_number": n, "sheet_number": number, "sheet_title": title,
            "title_read": {"status": status, "sources": sources}, **extra}


PAGES = [
    pg(4, "ROOF PLAN", {"caption": ["ROOF PLAN"]}, discipline="ME"),
    pg(5, None, {}, number="M-201.00", status="missing"),
    pg(6, "1ST FLOOR PLAN", {"title_block": "1ST FLOOR PLAN"}, number="A-101.00"),
    pg(7, "3RD FLOOR PLAN", {"model": "3RD FLOOR PLAN", "caption": ["3RD FLOOR PLAN"]}, number="A-103.00"),
]


def takeoff(not_read, title_only=()):
    total = TT.Total("Equipment", "PTAC", "Count", "per the filed set", 3.0, "ea", 1, "")
    return X.Takeoff([], [], TT.Result([], [], [total], []), None, tuple(not_read), tuple(title_only))


def test_only_the_caption_and_the_unread_sheets_are_listed():
    got = [i for i in H.title_items(PAGES) if not i["subject"].startswith("gap")]
    assert [(g["kind"], g["sheet"]) for g in got] == [(H.SHEET_NOT_READ, "set.pdf p4"), (H.SHEET_NOT_READ, "M-201.00")]
    assert CAPTION in got[0]["detail"] and UNREAD in got[1]["detail"]


def test_a_page_the_ledger_cannot_place_is_listed_however_old_its_row():
    old = [{"file_name": "set.pdf", "page_number": 1, "sheet_number": "S-001", "sheet_title": None},
           pg(2, None, {}, status="missing", index_state="failed")]
    assert [g["sheet"] for g in H.title_items(old)] == ["S-001", "set.pdf p2"]


@pytest.mark.parametrize("sheet,why", [("set.pdf p4", CAPTION), ("M-201.00", UNREAD)])
def test_every_output_names_the_sheet_and_the_total_is_at_least(sheet, why):
    got = H.title_items(PAGES)
    t = takeoff(H.unread_list(got))
    plain = P.plain(t, None)
    assert all(r.minimum and not r.checked and sheet in r.checked_text and why in r.checked_text for r in plain.rows)
    summary = P.summary(plain)
    assert any(sheet in line["text"] for line in summary["by_trade"]), summary["by_trade"]
    assert any(sheet in x["what"] and why in x["what"] for x in summary["left_out"])
    assert sheet in P.html(plain, project_name="Acme")
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.load_workbook(io.BytesIO(X.write(t, project_name="Acme", generated="today")))
    assert any(sheet in str(c.value) for row in wb.worksheets[0].iter_rows() for c in row)
    clash = json.dumps(H.add_to_clash({"status": "ready", "items": [], "not_checked": ["see set.pdf p4, M-201.00"]}, got))
    model = json.dumps(H.add_to_model({"status": "ready", "reason": None, "tracks": [{"track": "filed", "refused": []}]}, got))
    for out in (clash, model):
        assert sheet in out and why in out


def test_the_floor_says_where_its_name_came_from():
    line = TT.Total("Equipment", "PTAC", "Count", "per the filed set", 3.0, "ea", 1, "")
    rows = [P.Item("filed", "Equipment", "PTACs", 3.0, "ea", True, "", (("Roof", 3.0),))]
    out, _ = P._with_unread(rows, H.unread_list(H.title_items(PAGES[:1])))
    assert "roof" in out[0].caveat.lower() and CAPTION in out[0].caveat
    assert line.qty == 3.0


def test_every_sheet_is_named_not_only_the_last():
    got = H.title_items([pg(4, "ROOF PLAN", {"caption": ["ROOF PLAN"]}), pg(9, "2ND FLOOR PLAN", {"caption": ["2ND FLOOR PLAN"]})])
    rows = P.plain(takeoff(H.unread_list(got)), None).rows
    assert rows and all("set.pdf p4" in r.checked_text and "set.pdf p9" in r.checked_text for r in rows)


def test_a_caption_floor_is_not_said_to_come_from_the_title_block():
    pages = [pg(1, "2ND FLOOR PLAN", {"caption": ["2ND FLOOR PLAN"]}, number="A-102.00"),
             pg(2, "3RD FLOOR PLAN", {"title_block": "3RD FLOOR PLAN"}, number="A-103.00")]
    assert [sheet for _f, sheet in tb.single_source_floors(pages)] == ["A-103.00"]


def test_the_one_list_the_routes_read_holds_them(monkeypatch):
    import server

    class Cursor:
        def __init__(self, rows):
            self.rows = rows

        async def to_list(self, _n):
            return list(self.rows)

    class Coll:
        def __init__(self, rows):
            self.rows = rows

        def find(self, *_a):
            return Cursor(self.rows)

    class DB:
        document_page_index = Coll(PAGES)

        def __getitem__(self, _name):
            return Coll([])

    monkeypatch.setattr(server, "db", DB())
    rows = [dict(p, _id=f"p{p['page_number']}", file_id="f") for p in PAGES]

    async def inputs(_pid, **_how):
        return rows, {"f": {"_id": "f", "name": "set.pdf"}}, {"f"}

    async def none(_pid):
        return []

    monkeypatch.setattr(server, "_glyph_inputs", inputs)
    monkeypatch.setattr(server, "_set_decisions", none)
    got = asyncio.run(server._sheet_not_read_items("p"))
    assert [g["sheet"] for g in got if not g["subject"].startswith("gap")] == ["set.pdf p4", "M-201.00"]
