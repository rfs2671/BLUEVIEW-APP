"""COLUMNS IN THE TAKEOFF (lib.plan_takeoff_trades.column_lines), on synthetic rows only.

A painted plan's column is a row of its own (plan_walls COLUMN): size, material, perimeter, exposed faces and the faces the
drawing shows board on. A wall's length stops at its faces. The takeoff gives, per (set, sheet, floor, material, size):

  Concrete   count; length around (formwork); formwork SF = around x height
  Sheetrock  faces left exposed; wrap SF = the faces shown wrapped x height - only where board is drawn on the column;
             else the exposed length says "wrap not shown on the drawing" and there is no wrap SF
The height is the floor's deck height a person PICKED (lib.plan_deck_height, the walls' own source). With no pick no SF
is made: the SF lines are refused and say why. Nothing is made from a floor-to-floor.
Run alone: python -m pytest tests/test_takeoff_columns.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import plan_takeoff_trades as T  # noqa: E402
from lib import plan_walls as W  # noqa: E402
import test_deck_height as DH  # noqa: E402

SCALE = '3/16" = 1\'-0"'


def column(size=(12.0, 24.0), exposed=None, wrapped=0.0, sheet="A-102", title="SECOND FLOOR PLAN", scale=SCALE, cid=0):
    per = 2 * (size[0] + size[1])
    return {"_id": f"c{cid}", "record_type": "wall", "status": W.MEASURED, "page_id": "pg2", "file_id": "f1",
            "file_name": "AR.pdf", "page_number": 2, "sheet_number": sheet, "sheet_title": title, "ordinal": cid,
            "payload": {"kind": W.COLUMN, "track": "filed", "drawing_track": "filed", "material": "concrete",
                        "size_in": list(size), "perimeter_in": per, "exposed_in": per if exposed is None else exposed,
                        "wrapped_in": wrapped, "faces": [], "rect": [0, 0, 1, 1], "viewport": "PLAN", "scale_text": scale}}


def lines_of(r, trade=None, basis=None):
    return [l for l in r.lines if (trade is None or l.trade == trade) and (basis is None or l.basis == basis)]


def deck():
    types, qs, answers = DH._pick("2nd floor")
    return {"questions": qs, "answers": answers, "types": types}


def test_twelve_columns_read_as_one_line_per_size_with_the_sentence_a_contractor_reads():
    rows = [column(exposed=40.0, cid=k) for k in range(12)]          # 40 in exposed each: 480 in = 40 ft
    r = T.build(wall_rows=rows)
    n = lines_of(r, T.CONCRETE, "Count")
    assert len(n) == 1 and n[0].qty == 12 and n[0].item == 'Columns 12" x 24" concrete' and n[0].status == T.VERIFIED
    assert n[0].detail.startswith('12 columns 12" x 24", 72 ft around, 40 ft of faces left exposed'), n[0].detail
    assert lines_of(r, T.CONCRETE, "Around (LF, formwork length)")[0].qty == 72.0
    ex = lines_of(r, T.SHEETROCK, "Faces left exposed (LF)")[0]
    assert ex.qty == 40.0 and ex.note == T.WRAP_NOT_SHOWN
    # no deck height picked: no square feet, and the refusal says why
    assert not [l for l in r.lines if l.unit == "SF"]
    sf = [l for l in r.refused if l.basis == "Formwork SF (around x height)"]
    assert len(sf) == 1 and sf[0].reason == T.COLUMN_SF_REFUSED and sf[0].qty is None
    assert not [l for l in r.refused if l.basis.startswith("Wrap SF")]   # no board drawn: no wrap line at all


def test_formwork_and_wrap_square_feet_use_the_picked_deck_height_and_only_the_faces_shown_wrapped():
    rows = [column(exposed=60.0, wrapped=24.0, cid=k) for k in range(3)]
    r = T.build(wall_rows=rows, deck_height=deck())
    h_ft = 9 + 8 / 12                                                    # the pick DH._pick makes (o1: 9'-8")
    fw = lines_of(r, T.CONCRETE, "Formwork SF (around x height)")
    assert len(fw) == 1 and fw[0].qty == round(3 * 72 / 12 * h_ft, 2) and fw[0].status == T.VERIFIED
    assert "picked by Ann" in fw[0].note
    wr = lines_of(r, T.SHEETROCK, "Wrap SF (faces shown wrapped x height)")
    assert len(wr) == 1 and wr[0].qty == round(3 * 24 / 12 * h_ft, 2)
    assert lines_of(r, T.SHEETROCK, "Faces left exposed (LF)")[0].note == "board shown on 6 ft of these faces"
    # another floor has no pick: refused there, made here
    r2 = T.build(wall_rows=rows + [column(title="FIRST FLOOR PLAN", sheet="A-101", cid=9)], deck_height=deck())
    assert [l.level for l in r2.refused if l.basis.startswith("Formwork SF")] == ["FIRST FLOOR PLAN"]


def test_property_one_line_per_size_and_the_totals_add_every_column_once():
    import itertools
    sizes = [(12.0, 12.0), (12.0, 24.0), (14.0, 31.0), (12.02, 23.97)]    # the last is the 12 x 24 read a hair off
    for picks in itertools.product(range(3), repeat=4):
        rows, cid = [], 0
        for s, k in zip(sizes, picks):
            for _ in range(k):
                rows.append(column(size=s, cid=cid))
                cid += 1
        r = T.build(wall_rows=rows)
        counts = {l.item: l.qty for l in lines_of(r, T.CONCRETE, "Count")}
        want = {}
        for s, k in zip(sizes, picks):
            if k:
                key = f'Columns {round(s[0] * 2) / 2:g}" x {round(s[1] * 2) / 2:g}" concrete'
                want[key] = want.get(key, 0) + k
        assert counts == want, (picks, counts)
        tot = {t.item: t.qty for t in r.totals if t.trade == T.CONCRETE and t.basis == "Count"}
        assert tot == want
        around = sum(l.qty for l in lines_of(r, T.CONCRETE, "Around (LF, formwork length)"))
        assert abs(around - sum(2 * (s[0] + s[1]) * k for s, k in zip(sizes, picks)) / 12) < 0.05


def test_a_column_with_no_verified_scale_is_refused_not_counted():
    r = T.build(wall_rows=[column(scale="")])
    assert not lines_of(r, T.CONCRETE)
    assert [l.basis for l in r.refused if l.trade == T.CONCRETE] == ["Count"]


def test_a_painted_column_becomes_a_row_and_a_line_end_to_end():
    import test_walls_from_paint as P
    from test_walls_paint_columns import column_with
    read = P.read(P.plan_walls(column_with(walls=[(4.0, 10.0, 12.0, 80.0)])))
    result = {"walls": [], "columns": read["columns"], "viewports": [{"title": "PLAN", "scale": SCALE}]}
    page = {"page_id": "pg2", "file_id": "f1", "file_name": "AR.pdf", "page_number": 2, "sheet_number": "A-102",
            "sheet_title": "SECOND FLOOR PLAN"}
    rows = [r for r in W.wall_rows(result, page, track="filed") if (r["payload"] or {}).get("kind") == W.COLUMN]
    big = [r for r in rows if abs(r["payload"]["rect"][0] - 1000.0) < 0.5]      # the column the wall runs into (more_columns adds 5)
    assert len(big) == 1 and abs(big[0]["payload"]["exposed_in"] - 66.0) < 0.3
    r = T.build(wall_rows=big)
    assert lines_of(r, T.CONCRETE, "Count")[0].detail.startswith('1 column 12" x 24", 6 ft around, 5.5 ft of faces left exposed')


def test_the_workbook_and_the_plain_page_carry_the_column_lines():
    import io
    from openpyxl import load_workbook
    from lib import plan_takeoff_export as X
    from lib import plan_takeoff_plain as PL
    tk = X.build([], wall_rows=[column(exposed=40.0, cid=k) for k in range(2)])
    wb = load_workbook(io.BytesIO(X.write(tk, project_name="T")))
    assert X.details("Concrete") in wb.sheetnames and X.details("Sheetrock") in wb.sheetnames
    cells = " ".join(str(c.value) for row in wb[X.details("Concrete")].iter_rows() for c in row)
    assert '2 columns 12" x 24", 12 ft around' in cells
    whats = [(i.trade, i.what, i.qty) for i in PL.plain(tk).rows]
    assert ("Concrete", 'Columns 12" x 24" concrete: how many', 2) in whats, whats
    assert ("Sheetrock", 'Columns 12" x 24" concrete: faces left exposed (not in a wall)', 6.67) in whats, whats
