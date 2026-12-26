"""A step that fails for one sheet names that sheet in every output that shows a total. Invented sheets."""
import io
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "test")

from lib import plan_isolation as iso  # noqa: E402
from lib import plan_set_health as H  # noqa: E402
from lib import plan_takeoff_export as X  # noqa: E402
from lib import plan_takeoff_plain as P  # noqa: E402
from lib import plan_takeoff_trades as TT  # noqa: E402


def items(step, sheet="S-102.00"):
    failures = []
    iso.sheet_failed(failures, {"sheet_number": sheet, "file_name": "set.pdf", "page_number": 4}, step, ValueError("x"))
    if step in ("framing", "schedule"):
        return H.structure_not_read({"filed": {"summary": {"sheet_failures": failures}}})
    return H.sheets_not_read({"filed": {"sheet_failures": failures}})


def takeoff(not_read, trade="Structure", item="post"):
    total = TT.Total(trade, item, "Count", "per the filed set", 3.0, "ea", 1, "")
    return X.Takeoff([], [], TT.Result([], [], [total], []), None, not_read)


@pytest.mark.parametrize("step", sorted(iso.WHAT))
def test_every_output_names_the_sheet(step):
    got = items(step)
    unread = H.unread_list(got)
    t = takeoff(tuple(unread), *(("Structure", "post") if step in ("framing", "schedule") else ("Equipment", "PTAC")))
    plain = P.plain(t, None)
    summary = P.summary(plain)
    assert any("S-102.00" in line["text"] for line in summary["by_trade"]), summary["by_trade"]
    assert any("S-102.00" in x["what"] for x in summary["left_out"])
    assert "S-102.00" in P.html(plain, project_name="Acme")
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.load_workbook(io.BytesIO(X.write(t, project_name="Acme", generated="today")))
    assert any("S-102.00" in str(c.value) for row in wb.worksheets[0].iter_rows() for c in row)
    clash = H.add_to_clash({"status": "ready", "items": [], "not_checked": []}, got)
    assert "S-102.00" in json.dumps(clash)
    assert all(n["what"] and n["why"] for n in clash["not_checked"]), "the keys the screen and the workbook read"
    import openpyxl
    from lib.plan_clash import xlsx_bytes
    book = openpyxl.load_workbook(io.BytesIO(xlsx_bytes(clash)))
    assert any("S-102.00" in str(c.value) for s in book for r in s.iter_rows() for c in r)
    for model in ({"status": "ready", "reason": None, "tracks": [{"track": "filed", "refused": []}]},
                  {"status": "not_ready", "reason": "no rows", "tracks": []}):
        assert "S-102.00" in json.dumps(H.add_to_model(model, got))


@pytest.mark.parametrize("step", ["framing", "schedule", "symbols", "rooms", "plan", "tags", "door"])
def test_a_total_that_lost_a_sheet_is_at_least(step):
    trade, item = ("Structure", "post") if step in ("framing", "schedule") else ("Equipment", "PTAC")
    rows = P.plain(takeoff(tuple(H.unread_list(items(step))), trade, item), None).rows
    assert rows and all(r.minimum and not r.checked and "S-102.00" in r.checked_text for r in rows)


def test_nothing_failed_changes_nothing():
    rows = P.plain(takeoff(()), None)
    assert rows.rows[0].checked and not rows.not_checked
    assert H.add_to_clash({"not_checked": []}, []) == {"not_checked": []}


def test_the_whole_structure_step_failing_is_named_per_track():
    got = H.structure_not_read({}, RuntimeError("x"), ["filed", "post_co"])
    assert [g["track"] for g in got] == ["filed", "post_co"]
    assert "structural sheets" in json.dumps(H.add_to_clash({"not_checked": []}, got))


def test_the_routes_read_the_one_list():
    src = (Path(__file__).resolve().parent.parent / "server.py").read_text(encoding="utf-8")
    assert src.count("_sheet_not_read_items(") == 4 and "structure_not_read(structure_results)" in src
