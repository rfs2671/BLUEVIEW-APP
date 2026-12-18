"""A room area the drawing PRINTS (plan label, Light & Air table) reads as what it is.

Found by a full pass on Baily: every stated-area row came out on the plain page as "the wall type is
not marked on the drawing", and the full list led with "[no room map could be built (ValueError: ...)]".
Neither is true. A contractor reads, for each kind:
  twice    Printed on the drawing: 126 SF (plan label and apartment table agree). Not measured.
  plan     Printed on the plan: 46 SF. Not measured.
  table    Printed in the apartment table: 126 SF. Not measured.
  refused  Not stated: ... both figures ... Neither figure is used.
The engineer's reason is kept, after "Detail:", and never leads a line. None of it is a total, and none
of it is ever "checked". The apartment the table names is stored on the row and shown.
"""
from __future__ import annotations

import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from openpyxl import load_workbook  # noqa: E402

from lib import plan_areas as A  # noqa: E402
from lib import plan_takeoff_export as X  # noqa: E402
from lib import plan_takeoff_plain as PL  # noqa: E402
import test_plan_areas_printed_room_labels as L  # noqa: E402

WHY = "no room map could be built (ValueError: no wall types found in the sheet legend)"
PAGE = {"project_id": "p", "company_id": "c", "file_id": "f1", "file_hash": "h", "file_name": "AR.pdf",
        "page_id": "pg", "page_number": 15, "sheet_number": "A-102.00", "sheet_title": "2ND FLOOR PLAN",
        "discipline": "A"}
SOURCES = {"f1": {"file_id": "f1", "file_name": "AR.pdf", "set_name": "filed set"}}


def _boxes():
    return (L._label("BEDROOM #1", "126SF", 300, 300)            # label + table agree (APT 2B)
            + L._label("BATHROOM", "46SF", 600, 300)             # the table lists no bathroom
            + L._label("LIVING ROOM", "171SF", 900, 300)         # label 171, table says 180: disagree
            + L._table(["APT 2B", ("BEDROOM #1", "126"), ("LIVING ROOM", "180"), ("OFFICE", "125")]))


def _stored():
    class P:
        directed_word_boxes = _boxes()
    return A.area_rows(A.stated_only(P(), WHY), PAGE)


def _takeoff():
    return X.build([], _stored(), SOURCES)


def _lines(t):
    out = {}
    for l in t.refused:
        out.setdefault(l.stated or "-", []).append(l)
    return out


TWICE = "Printed on the drawing: 126 SF (plan label and apartment table agree). Not measured."
PLAN = "Printed on the plan: 46 SF. Not measured."
TABLE = "Printed in the apartment table: 125 SF. Not measured."


def test_the_stored_row_carries_the_apartment_the_table_names():
    rows = _stored()
    bed = [r for r in rows if r["payload"]["name"] == "BEDROOM #1"]
    assert [(r["unit"], r["payload"]["apartment"]) for r in bed] == [("2B", "2B")]
    floor = [r for r in rows if r["payload"]["name"] == "BATHROOM"]
    assert [(r["unit"], r["payload"]["apartment"]) for r in floor] == [(None, None)]   # a label is never given one


def test_each_kind_leads_its_full_list_line_with_what_is_printed_and_the_engineer_text_is_detail_only():
    t = _takeoff()
    got = _lines(t)
    assert set(got) == {"twice", "plan", "table", "refused"}
    reasons = {k: [l.reason for l in v] for k, v in got.items()}
    assert reasons["twice"] == [TWICE + " Detail: " + [l for l in got["twice"]][0].reason.split(" Detail: ", 1)[1]]
    assert reasons["plan"][0].startswith(PLAN) and reasons["table"][0].startswith(TABLE)
    for k, rs in reasons.items():
        for r in rs:
            assert not r.startswith(("no room map", "stated ", "REFUSED"))
            assert "ValueError" not in r.split(" Detail: ")[0]          # engineer text only in the detail
    both = " ".join(reasons["refused"])
    assert "171" in both and "180" in both and "Neither figure is used" in both


def test_the_workbooks_not_checked_sheet_says_the_same_and_the_apartment_is_shown():
    wb = load_workbook(io.BytesIO(X.write(_takeoff(), project_name="Baily", generated="2026-12-16")))
    ws = wb[X.details(X.REFUSED_SHEET)]
    rows = [r for r in ws.iter_rows(min_row=1, values_only=True) if r and r[1]]
    hdr = [i for i, r in enumerate(rows) if r[0] == "Trade"][0]
    body = rows[hdr + 1:]
    reasons = [r[8] for r in body]
    assert any(x.startswith(TWICE) for x in reasons) and any(x.startswith(PLAN) for x in reasons)
    assert any(x.startswith(TABLE) for x in reasons)
    two_b = [r for r in body if r[2] == "2B" and r[8].startswith(TWICE)]
    assert two_b and two_b[0][1] == "BEDROOM #1"


def test_the_plain_page_prints_the_figure_and_never_the_wall_type_reason():
    p = PL.plain(_takeoff(), None)
    page = PL.html(p, project_name="Baily", generated="2026-12-16")
    assert TWICE in page and PLAN in page and TABLE in page
    assert "Apartment 2B" in page and "Floor level" in page
    assert "wall type is not marked" not in page and "ValueError" not in page
    assert [q.sentence for q in p.printed if q.kind == "twice"] == [TWICE]
    # the printed figures are COUNTED now (Plain.areas, as printed); only the room where the plan and the table
    # print different areas stays left out, in true words
    whats = {n.what for n in p.not_checked}
    assert whats == {"the plan's labels and the apartment table print different areas for the same room"}
    assert PL.area_totals(p, "filed")["rooms"] == 3 and PL.area_totals(p, "filed")["sf"] == 126 + 46 + 125 and PL.area_totals(p, "filed")["disagree"] == 2
    assert PL.short_reason("Areas", "Printed on the plan: 46 SF. Not measured.") != "the wall type is not marked on the drawing"


def test_a_printed_room_area_is_never_in_a_total_and_never_checked():
    t = _takeoff()
    assert t.lines == [] and all(l.qty is None for l in t.refused)          # nothing verified, no quantity
    p = PL.plain(t, None)
    assert p.rows == []                                                      # no row of any total
    page = PL.html(p, project_name="Baily", generated="2026-12-16")
    assert "NOT in any" in page and "Yes" not in page.split(PL.PRINTED_TITLE)[1].split("By floor")[0]
    wb = load_workbook(io.BytesIO(X.write(t, project_name="Baily", generated="2026-12-16")))
    for ws in wb.worksheets:
        if ws.title.startswith("Totals"):
            assert not [r for r in ws.iter_rows(min_row=2, values_only=True) if any(r)]
    # the printed figure is outside every quantity of the plain sheet
    plain_ws = wb[X.PLAIN_SHEET]
    # ... except in the table that is labelled "as printed on the drawings (not measured)", the only place it is a number
    rows = list(plain_ws.iter_rows(values_only=True))
    start = [i for i, r in enumerate(rows) if r[0] and str(r[0]).startswith(PL.AREA_TITLE)][0]
    end = [i for i, r in enumerate(rows) if r[0] and str(r[0]).startswith(PL.PRINTED_TITLE)][0]
    assert start < end
    assert not any(isinstance(c, (int, float)) for i, row in enumerate(rows) if not start <= i < end for c in row)
