"""Every plan export says it is beta, and no export promises a number is "sure".

The words live in ONE module per side (lib/plan_words.py and frontend/src/utils/planWords.js): the two
must say the same, and emptying the beta line there removes it everywhere."""
import io
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from openpyxl import load_workbook  # noqa: E402

from lib import plan_clash as C  # noqa: E402
from lib import plan_takeoff_export as X  # noqa: E402
from lib import plan_takeoff_plain as PL  # noqa: E402
import test_takeoff_plain_list as TP  # noqa: E402

BETA = "Beta. Check these numbers against the drawings before you order or build."
JS = HERE.parents[1] / "frontend" / "src" / "utils" / "planWords.js"


def _cells(ws):
    return [str(c) for r in ws.iter_rows(values_only=True) for c in r if c not in (None, "")]


def _page(p, **kw):
    return PL.html(p, project_name="588 Boyland", generated="2026-12-23", **kw)


def _plain():
    t = TP._takeoff()
    return t, PL.plain(t, t.height)


def test_the_takeoff_workbook_first_sheet_says_beta_under_its_title():
    wb = load_workbook(io.BytesIO(X.write(TP._takeoff(), project_name="588 Boyland", generated="2026-12-23")))
    ws = wb.worksheets[0]
    assert ws.title == "Takeoff"
    assert ws["A2"].value == BETA
    assert "What to order" not in " ".join(_cells(ws)) and "Count sure" not in " ".join(_cells(ws))


def test_the_pdf_page_says_beta_before_any_number_and_has_the_new_words():
    _t, p = _plain()
    page = _page(p)
    body = re.sub(r"<style>.*?</style>", " ", page, flags=re.S)
    assert BETA in body and body.index(BETA) < body.index("<h2>")
    assert "What to order" not in body and "Count sure" not in body
    assert "How we know" in body and "Read from the drawings" in body


def test_the_clash_workbook_first_sheet_says_beta():
    wb = load_workbook(io.BytesIO(C.xlsx_bytes(TP._clash_payload(), project_name="588 Boyland", generated="2026-12-23")))
    assert wb.worksheets[0]["A2"].value == BETA
    empty = {"status": "not_ready", "reason": "no list yet", "items": [], "not_checked": [], "inconsistencies": []}
    wb = load_workbook(io.BytesIO(C.xlsx_bytes(empty)))
    assert wb.worksheets[0]["A2"].value == BETA


def test_the_beta_line_is_removed_in_one_place(monkeypatch):
    from lib import plan_words as W
    monkeypatch.setattr(W, "BETA_LINE", "")
    t, p = _plain()
    text = _page(p)
    for data in (X.write(t), C.xlsx_bytes(TP._clash_payload())):
        ws = load_workbook(io.BytesIO(data)).worksheets[0]
        text += " ".join(_cells(ws))
        assert ws["A2"].value not in ("", None)          # no empty line is left behind
    assert "Beta." not in text


def _status(**kw):
    base = dict(set_key="filed", trade="Doors and windows", what="Type A door", qty=4, unit="each", checked=True, why="")
    base.update(kw)
    return PL.Item(**base).checked_text


def test_each_row_says_read_checked_by_a_person_or_not_finished():
    assert _status() == "Read from the drawings"
    assert _status(checked_by=("Ann Lee",)) == "Checked by Ann Lee"
    assert _status(checked_by=("Ann Lee", "Bo Ray")) == "Checked by Ann Lee and Bo Ray"
    assert _status(part_checked_by=("Ann Lee",)) == "Read from the drawings, partly checked by Ann Lee"
    no = _status(checked=False, qty=None, why="Not counted for the whole building - floor 3 not read")
    assert no == "Not finished. Not counted for the whole building - floor 3 not read"
    assert _status(checked=False, why="Not checked – floors and total disagree") == "Not finished. Floors and total disagree"
    least = _status(checked=False, minimum=True)
    assert least.startswith("Not finished. At least this many")
    for said in (_status(), no, least, _status(checked_by=("Ann Lee",))):
        assert not said.startswith(("Yes", "No ", "No -"))


def test_a_person_confirmed_count_names_the_person_only_for_what_they_confirmed():
    said = "counted by Ann Lee, Project Manager, 17 Dec 2026: confirmed by a person from the drawing"
    line = X.Line("Doors & windows", "Door", "type A", "Floor", "FIRST FLOOR PLAN", 4.0, "ea", "", "A-100.00", "", said, "s")
    other = line._replace(level="SECOND FLOOR PLAN", check="schedule QTY 8 agrees")
    one = PL.plain(X.Takeoff([line], []))
    assert [r.how for r in one.rows] == ["Checked by Ann Lee"]
    both = PL.plain(X.Takeoff([line, other], []))
    assert [r.how for r in both.rows] == ["Read from the drawings, partly checked by Ann Lee"]
    assert PL.summary(one)["checked_by_person"] == 1 and PL.summary(both)["checked_by_person"] == 0


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_both_sides_use_the_same_words():
    from lib import plan_words as W
    src = JS.read_text(encoding="utf-8")
    m = re.search(r"export const BETA_LINE = (\"[^\"]*\");", src)
    assert m and json.loads(m.group(1)) == W.BETA_LINE == BETA
    block = re.search(r"export const LABELS = (\{.*?\n\});", src, re.S).group(1)
    got = json.loads(subprocess.run(["node", "-e", f"console.log(JSON.stringify({block}))"], capture_output=True,
                                    text=True, encoding="utf-8", check=True).stdout)
    assert got == W.LABELS


def test_not_finished_is_said_once_with_its_reason():
    from lib import plan_words as W
    assert W.not_finished("not finished: 2nd floor (no wall was read)") == "Not finished. 2nd floor (no wall was read)"
    assert W.not_finished("No, at least 12 feet - not finished: 2nd floor") == "Not finished. At least 12 feet - still open: 2nd floor"
