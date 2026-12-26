"""An empty problem list says what was compared, and never looks like a clean bill: the first sheet of the
workbook carries the sentence and the limits, not headers with no rows."""
import io
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from openpyxl import load_workbook  # noqa: E402

from lib import plan_clash as C  # noqa: E402

NONE = "No problems found in what the app could check"


def _payload(**summary):
    return {"status": "ready", "items": [], "inconsistencies": [],
            "summary": {"flags": 0, "within_tolerance": 0, **summary},
            "not_checked": list(C.STANDING_LIMITS) + [{"what": "SW 3 braced frame", "why": "not placed"}]}


def _first_sheet(payload):
    ws = load_workbook(io.BytesIO(C.xlsx_bytes(payload, project_name="p", generated="2026-12-23"))).worksheets[0]
    return "\n".join(str(c) for r in ws.iter_rows(values_only=True) for c in r if c)


def test_compared_and_nothing_found_says_so_then_the_limits():
    text = _first_sheet(_payload(compared={"frames": 12, "pipes": 40}))
    assert NONE in text and "What was not checked" in text
    assert text.index(NONE) < text.index("What was not checked")
    assert "pipes on the plumbing plans with the steel walls and braces" in text
    for limit in ("The roof", "sleeves", "Air ducts", "Heights", "1 other place"):
        assert limit in text, limit
    assert "P-105" not in text


def test_no_pipes_read_is_nothing_compared_not_a_clean_list():
    text = _first_sheet(_payload(compared={"frames": 12, "pipes": 0}))
    assert "Nothing was compared: no plumbing plans were read" in text and NONE not in text
    text = _first_sheet(_payload(compared={"frames": 0, "pipes": 9}))
    assert "Nothing was compared: no steel walls or braces were read" in text and NONE not in text
    text = _first_sheet(_payload(compared={"frames": 0, "pipes": 0}))
    assert "no plumbing plans and no steel walls or braces were read" in text


def test_an_empty_list_that_does_not_say_what_it_compared_is_not_called_clean():
    text = _first_sheet(_payload())
    assert NONE not in text and "Nothing is known" in text and "does not mean the drawings are clear" in text


def test_each_comparison_that_was_made_is_named():
    p = dict(_payload(), comparisons=[{"track": "filed", "done": ["pipes on P-201 with the concrete walls"], "not_done": []}])
    text = _first_sheet(p)
    assert NONE in text and "Compared: pipes on P-201 with the concrete walls." in text
    assert "sleeves through concrete" not in text                                # it was compared: the sheet does not say both
    p["comparisons"][0].update(done=[], not_done=["pipes with the concrete walls"])
    text = _first_sheet(p)
    assert NONE not in text and "The drawings were not compared, so nothing is known about them." in text


def test_the_route_passes_on_what_was_compared():
    rows = [{"record_type": "clash_summary", "emit_version": C.EMIT_VERSION, "computed_at": "2026-12-14T00:00:00",
             "summary": {"compared": {"frames": 3, "pipes": 0}}}]
    assert C.route_payload(rows)["summary"]["compared"] == {"frames": 3, "pipes": 0}
