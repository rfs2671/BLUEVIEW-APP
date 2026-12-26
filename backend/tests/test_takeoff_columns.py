"""COLUMNS IN THE TAKEOFF (lib.plan_takeoff_trades.column_lines), on synthetic rows only.

A painted plan's column is a row of its own (plan_walls COLUMN): size, material, perimeter, exposed faces and the faces the
drawing shows board on. A wall's length stops at its faces. The takeoff gives, per (set, sheet, floor, material, size):

  Concrete   count; length around (formwork); formwork SF = around x height
  Sheetrock  faces left exposed; wrap SF = the faces shown wrapped x height - only where board is drawn on the column;
             else the exposed length says "wrap not shown on the drawing" and there is no wrap SF
The height is the floor's deck height a person PICKED (lib.plan_deck_height, the walls' own source). With no pick no SF
is made: the SF lines are refused and say why. Nothing is made from a floor-to-floor.
Every column here is one the structural plan draws at its place (`structure`), so its count is confirmed; how the
structural plan decides and the architect's drawing corroborates is tests/test_column_proof.py.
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


PPI = 1.125
BOX = [0.0, 0.0, 3000.0, 2000.0]


def column(size=(12.0, 24.0), exposed=None, wrapped=0.0, sheet="A-102", title="SECOND FLOOR PLAN", scale=SCALE, cid=0):
    per = 2 * (size[0] + size[1])
    cx, cy = 100.0 + 60.0 * (cid % 40), 100.0 + 60.0 * (cid // 40)
    a, b = size[1] * PPI / 2.0, size[0] * PPI / 2.0
    q = [[cx - a, cy - b], [cx + a, cy - b], [cx + a, cy + b], [cx - a, cy + b]]
    pg = 2 if sheet == "A-102" else 1
    return {"_id": f"c{cid}", "record_type": "wall", "status": W.MEASURED, "page_id": f"pg{pg}", "file_id": "f1",
            "file_name": "AR.pdf", "page_number": pg, "sheet_number": sheet, "sheet_title": title, "ordinal": cid,
            "payload": {"kind": W.COLUMN, "track": "filed", "drawing_track": "filed", "material": "concrete",
                        "size_in": list(size), "perimeter_in": per, "exposed_in": per if exposed is None else exposed,
                        "wrapped_in": wrapped, "faces": [], "rect": [q[0][0], q[0][1], q[2][0], q[2][1]], "quad": q,
                        "viewport": "PLAN", "scale_text": scale, "viewport_box": BOX, "stands": "free",
                        "printed_size": None, "unlayered_version": 6}}


def structure(rows):
    """One structural column registered at each column row's place (the structural plan of the row's own page)."""
    out = []
    for r in rows:
        p = r["payload"]
        out.append({"record_type": "structure", "element": "column", "placement": "placed", "polygon_a": p["quad"],
                    "a_sheet": {k: r[k] for k in ("page_id", "file_id", "page_number", "sheet_number")},
                    "s_sheet": {"sheet_number": "S-201"}, "label": "S-201 column", "attrs": {"drawn_as": "at_level"},
                    # as the clash lane stores it (lib.plan_structural.run_track, #1137 e8e0b3f2)
                    "registration": {"dx": 1.0, "dy": 0.0, "usable": True, "anchors": 3000, "margin": 5.0,
                                     "anchor_fraction": 0.9, "rms_in": 0.5, "max_in": 1.0, "verdict": "usable",
                                     "a_sheet": {k: r[k] for k in ("page_id", "file_id", "page_number", "sheet_number")}}})
    # the pass's track row: what the structural reader skipped on each page (none here)
    pairs = {r["page_id"]: {"s": "S-201", "a": r["sheet_number"], "skipped": [],
                            "a_sheet": {k: r[k] for k in ("page_id", "file_id", "page_number", "sheet_number")},
                            "s_sheet": {"sheet_number": "S-201"}, "registration": {"dx": 1.0, "dy": 0.0, "usable": True}}
             for r in rows}
    out.append({"record_type": "structure_track", "track": "filed", "pairs": list(pairs.values())})
    return out


def build(rows, **kw):
    return T.build(wall_rows=rows, structure_rows=structure(rows), **kw)


def lines_of(r, trade=None, basis=None):
    return [l for l in r.lines if (trade is None or l.trade == trade) and (basis is None or l.basis == basis)]


def deck():
    # a person's pick as the drawings' slab options store it: the slab; the height is worked out from it
    types = DH.dh.full_height_types(DH.LEGEND)
    qs = list(DH._qs().values())
    a = DH.dh.make_answer("p", "c", DH._qs()["2nd floor"], "o1", user_id="u", name="Ann", role="pm",
                          now=DH.datetime(2026, 12, 18, tzinfo=DH.timezone.utc))
    answers = {a["_id"]: a}
    return {"questions": qs, "answers": answers, "types": types}


def test_twelve_columns_read_as_one_line_per_size_with_the_sentence_a_contractor_reads():
    rows = [column(exposed=40.0, cid=k) for k in range(12)]          # 40 in exposed each: 480 in = 40 ft
    r = build(rows)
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
    r = build(rows, deck_height=deck())
    h_ft = 9 + 8 / 12                                                    # the pick DH._pick makes (o1: 9'-8")
    fw = lines_of(r, T.CONCRETE, "Formwork SF (around x height)")
    assert len(fw) == 1 and fw[0].qty == round(3 * 72 / 12 * h_ft, 2) and fw[0].status == T.VERIFIED
    # the slab is the structural plan's and Ann confirmed it: the note says where the height comes from, and names her and the day
    # (deck() stores her answer at midnight UTC on Dec 18, which is the evening of Dec 17 in New York)
    assert fw[0].note.startswith("height worked out from the drawings:") and "that Ann picked on Dec 17, 2026" in fw[0].note, fw[0].note
    wr = lines_of(r, T.SHEETROCK, "Wrap SF (faces shown wrapped x height)")
    assert len(wr) == 1 and wr[0].qty == round(3 * 24 / 12 * h_ft, 2)
    assert lines_of(r, T.SHEETROCK, "Faces left exposed (LF)")[0].note == "board shown on 6 ft of these faces"
    # another floor has no pick: refused there, made here
    r2 = build(rows + [column(title="FIRST FLOOR PLAN", sheet="A-101", cid=9)], deck_height=deck())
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
        r = build(rows)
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
    r = build([column(scale="")])
    assert not lines_of(r, T.CONCRETE)
    assert [l.basis for l in r.refused if l.trade == T.CONCRETE] == ["Count"]


def test_a_painted_column_becomes_a_row_and_a_line_end_to_end():
    import test_walls_from_paint as P
    from test_walls_paint_columns import column_with
    read = P.read(P.plan_walls(column_with(walls=[(4.0, 10.0, 12.0, 80.0)])))
    result = {"walls": [], "columns": read["columns"], "viewports": [{"title": "PLAN", "scale": SCALE, "bbox": [400.0, 0.0, 1600.0, 1000.0]}]}
    page = {"page_id": "pg2", "file_id": "f1", "file_name": "AR.pdf", "page_number": 2, "sheet_number": "A-102",
            "sheet_title": "SECOND FLOOR PLAN"}
    rows = [r for r in W.wall_rows(result, page, track="filed") if (r["payload"] or {}).get("kind") == W.COLUMN]
    big = [r for r in rows if abs(r["payload"]["rect"][0] - 1000.0) < 0.5]      # the column the wall runs into (more_columns adds 5)
    assert len(big) == 1 and abs(big[0]["payload"]["exposed_in"] - 66.0) < 0.3
    r = build(big)
    assert lines_of(r, T.CONCRETE, "Count")[0].detail.startswith('1 column 12" x 24", 6 ft around, 5.5 ft of faces left exposed')


def test_the_workbook_and_the_plain_page_carry_the_column_lines():
    import io
    from openpyxl import load_workbook
    from lib import plan_takeoff_export as X
    from lib import plan_takeoff_plain as PL
    cols = [column(exposed=40.0, cid=k) for k in range(2)]
    tk = X.build([], wall_rows=cols, structure_rows=structure(cols))
    wb = load_workbook(io.BytesIO(X.write(tk, project_name="T")))
    assert X.details("Concrete") in wb.sheetnames and X.details("Sheetrock") in wb.sheetnames
    cells = " ".join(str(c.value) for row in wb[X.details("Concrete")].iter_rows() for c in row)
    assert '2 columns 12" x 24", 12 ft around' in cells
    whats = [(i.trade, i.what, i.qty) for i in PL.plain(tk).rows]
    assert ("Concrete", 'Columns 12" x 24" concrete: how many', 2) in whats, whats
    assert ("Sheetrock", 'Columns 12" x 24" concrete: faces left exposed (not in a wall)', 6.67) in whats, whats
