"""The columns counted by mark reach the takeoff, its not-checked list, the clash check and the 3D model."""
from __future__ import annotations

import os
import sys
from collections import Counter

import pytest

fitz = pytest.importorskip("fitz")

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import test_columns_by_mark as G  # noqa: E402
import test_plan_model3d as M3  # noqa: E402
from lib import plan_clash_concrete as X  # noqa: E402
from lib import plan_column_certificate as CERT  # noqa: E402
from lib import plan_columns_by_mark as CM  # noqa: E402
from lib import plan_model3d as M  # noqa: E402
from lib import plan_structural as S  # noqa: E402
from lib import plan_takeoff_export as TX  # noqa: E402
from lib import plan_takeoff_plain as PL  # noqa: E402
from lib import plan_takeoff_trades as T  # noqa: E402
from lib.plan_page import open_page  # noqa: E402


def _set_with_a_contradiction_and_an_architect(tmp_path):
    """A generated set; one more column drawn at a size the schedule does not give it; an architect's plan that leaves one
    column out."""
    made = G.make_set(5, tmp_path, style="C", rotation=0, layered=False, beside=False)
    doc = fitz.open(made["path"])
    plan = G.Sheet.__new__(G.Sheet)
    plan.page, plan.doc, plan.rotation, plan.layered, plan.ocgs = doc[1], doc, 0, False, {}
    for a, b in (((1440, 800), (1580, 800)), ((1580, 800), (1580, 1010)), ((1580, 1010), (1440, 1010)), ((1440, 1010), (1440, 800))):  # its bay of the slab
        plan.line(a, b, width=0.25)
    bad = made["marks"][1]
    a, b = made["cells"][bad][1]
    r = G.outline(plan, 1210, 830, (a, b + 6), False)                  # on the slab, in line with the others
    plan.rect(*r)
    G.speckle(plan, *r, __import__("random").Random(1))
    plan.text(1210, 830, bad)
    arch = G.Sheet(doc, 0, False)
    arch.text(700, 1040, '3/16" = 1\'-0"', size=10)
    left_out = made["marks"][0]
    spot = iter((250 + 130 * i, 250 + 160 * j) for j in range(4) for i in range(9))
    for m, n in made["truth"].items():
        for _ in range(n - (m == left_out)):
            x, y = next(spot)
            r = G.outline(arch, x, y, made["cells"][m][1], False)
            arch.rect(*r, fill=(0, 0, 0))
            arch.text(x, r[1] - 6, m)
    arch.slab()
    path = str(tmp_path / "wired.pdf")
    doc.save(path)
    rows = G.pages() + [{"page_id": "a", "page_number": 3, "sheet_number": "A-101", "sheet_title": "2ND FLOOR PLAN",
                         "discipline": "A"}]
    return made, bad, left_out, rows, lambda p: open_page(path, p["page_number"])


def _takeoff(track_row, extra=()):
    result = T.build(structure_rows=[track_row, *extra])
    tk = TX.Takeoff([], [], result, None)
    return result, PL.plain(tk)


def test_the_takeoff_shows_columns_by_size_and_floor_and_the_disagreements_with_both_sheets(tmp_path):
    made, bad, left_out, rows, opener = _set_with_a_contradiction_and_an_architect(tmp_path)
    cs = CM.read_set(rows, opener)
    row = S.track_row("filed", {"summary": {"columns_by_mark": CM.report(cs)}, "rows": []}, project_id="p", company_id="c")
    # a column the structure step also placed as an element is not counted a second time
    placed = {"record_type": "structure", "track": "filed", "element": "column", "tag": bad, "placement": "placed",
              "level": "FLOOR_2",
              "attrs": {"system": "concrete_column"}, "registration": {}}
    result, plain = _takeoff(row, [placed])
    assert not any(l.item == "column" for l in result.lines + result.refused)

    sizes = Counter()
    for m, n in made["truth"].items():
        a, b = made["cells"][m][1]
        sizes[f"{min(a, b)}x{max(a, b)}"] += n
    got = {(l.item, l.level): l.qty for l in result.lines}
    (unsized,) = [k for k in got if "size to settle" in k[0]]
    assert got.pop(unsized) == 1.0 and unsized[1] == "2nd floor"
    assert got == {(f"Concrete column {s}", "2nd floor"): float(n) for s, n in sizes.items()}

    # the number is every column drawn (the set's own stray mark and unmarked outline make it "at least"); the sizes in
    # agreement leave the one in question out, and say so
    cols = [r for r in plain.rows if r.what.startswith("Concrete columns")]
    assert sum(r.qty for r in cols) == sum(sizes.values()) + 1
    assert all(r.minimum and not r.checked for r in cols)
    assert all("not in this figure" in r.minimum_why for r in cols if "size to settle" not in r.what)

    words = [n.what for n in plain.not_checked + plain.please_check()]
    want_bad = [w for w in words if w.startswith(f"Column {bad}, 2nd floor") and "drawn" in w]
    assert want_bad and "S-102" in want_bad[0] and "S-301" in want_bad[0], words
    want_arch = [w for w in words if w.startswith(f"Column {left_out}, 2nd floor") and "differ" in w]
    assert want_arch and "S-102" in want_arch[0] and "A-101" in want_arch[0], words
    assert "it could not be confirmed from the drawings" not in words


def test_a_finished_floor_is_a_plain_number():
    proven = [CERT.proof(p, True, "seen") for p in CERT.PROOFS]
    row = {"record_type": "structure_track", "track": "filed", "columns_by_mark": {
        "schedule_sheets": ["S-301"], "schedule_levels": {"FLOOR_2": ["C1"], "FLOOR_3": ["C1"]}, "floors": {
            "FLOOR_2": {"count": 3, "sheet": "S-102", "by_size": {"12X24": 3}, "named": [{"kind": "dashed", "open": False}], "certificate": proven},
            "FLOOR_3": {"count": 2, "sheet": "S-103", "by_size": {"12X24": 2}, "named": [], "certificate": proven}}}}
    result, plain = _takeoff(row)
    (r,) = [r for r in plain.rows if r.what.startswith("Concrete columns")]
    assert (r.what, r.qty, r.checked, r.minimum, r.floors) == ("Concrete columns 12x24", 5, True, False, (("2", 3), ("3", 2)))
    # what is drawn broken is said, and does not unfinish the floor
    assert [("not counted on this floor" in l.reason) for l in result.refused] == [True]


def test_the_structure_step_hands_the_counts_to_the_takeoff_with_no_plan_to_pair(tmp_path):
    made = G.make_set(3, tmp_path)
    out = S.run_track(G.pages()[:2], lambda p: open_page(made["path"], p["page_number"]), track="filed")
    row = S.track_row("filed", out, project_id="p", company_id="c")
    result, _plain = _takeoff(row)
    assert sum(l.qty for l in result.lines) == sum(made["truth"].values())


def _column_row(level="FLOOR_2", box=(100, 100, 118, 136)):
    """A row as run_track stores one for a column counted by mark."""
    x0, y0, x1, y1 = box
    element = CM.merge([], {"sheets": {("s", "S-1", 1): {"columns": [{
        "mark": "C1", "printed": "C1", "polygon": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]], "shape": "rect", "by": "inside",
        "drawn_in": [12.0, 24.0]}]}}, "schedule": {"sheets": ["S-301"]}},
        {"page_id": "s", "sheet_number": "S-1", "page_number": 1})[0]
    row = M3.post(1, level, element["polygon"])
    row.update(element=element["element"], tag=element["tag"], attrs=dict(element["attrs"], size="12X24"))
    return row


def test_a_column_is_an_obstacle_in_the_clash_check_with_its_drawn_outline():
    a = {"page_id": "a2", "sheet_number": "A-102", "sheet_title": "2ND FLOOR PLAN"}
    st = {"page_id": "s2", "sheet_number": "S-102", "sheet_title": "2ND FLOOR FRAMING PLAN"}
    pl = {"page_id": "p2", "sheet_number": "P-102", "sheet_title": "2ND FLOOR PLUMBING PLAN"}
    row = dict(_column_row(), a_sheet=a, s_sheet=st)
    row["registration"] = dict(row["registration"], wall_share_best=0.8, wall_share_second=0.2, wall_check=True)    # the S pair's wall check
    riser = dict(M3.stack(1, "FLOOR_2", 109.0, 118.0), a_sheet=a, arch_page_id="a2", arch_sheet="A-102",
                 plumbing_page_id="p2", plumbing_sheet="P-102")
    res = X.check_concrete([row], [riser], [], [a, st, pl], scales={"a2": 1.5})
    hits = res["flags"] + res["within_tolerance"]
    assert hits and "column C1" in str(hits[0]), res["not_checked"]
    assert "100" in str(hits[0]) and "136" in str(hits[0]), hits[0]           # the drawn outline goes with it
    # the control: with no column there is nothing to hit
    none = X.check_concrete([], [riser], [], [a, st, pl], scales={"a2": 1.5})
    assert not none["flags"] and not none["within_tolerance"]


def test_a_column_is_drawn_in_the_3d_model():
    row = _column_row()
    before = M3.build()
    after = M3.build(mutate=lambda W, St, K, A: St.append(row))
    cols = lambda m: [e for e in m["elements"] if e["level"] == "FLOOR_2" and e["kind"] == "column"]  # noqa: E731
    assert len(cols(after)) == len(cols(before)) + 1


def test_a_column_drawn_broken_is_not_drawn_above_the_slab():
    row = _column_row()
    row["attrs"] = dict(row["attrs"], drawn_as="below")
    before = M3.build()
    after = M3.build(mutate=lambda W, St, K, A: St.append(row))
    cols = lambda m: [e for e in m["elements"] if e["level"] == "FLOOR_2" and e["kind"] == "column"]  # noqa: E731
    assert len(cols(after)) == len(cols(before))
    assert any("ends below this floor" in str(r) for r in after["refused_detail"])


def test_a_column_standing_in_a_wall_shares_no_face_with_it_and_nothing_is_cut():
    els = [{"kind": "wall", "level": "FLOOR_2", "shapes": [("rect", 0, 9, 100, 27)], "z0": 0.0, "z1": 10.0},
           {"kind": "column", "level": "FLOOR_2", "shapes": [("rect", 20, 9, 38, 45)], "z0": 0.0, "z1": 10.0},
           {"kind": "column", "level": "FLOOR_2", "shapes": [("rect", 200, 9, 218, 45)], "z0": 0.0, "z1": 10.0}]
    M._columns_proud(els)
    wall, inside, clear = els
    assert wall["shapes"] == [("rect", 0, 9, 100, 27)]
    _k, x0, y0, x1, y1 = inside["shapes"][0]
    assert x0 < 20 and y0 < 9 and x1 > 38 and y1 > 45 and inside["z0"] < 0.0 and inside["z1"] > 10.0
    assert x1 - x0 < 18.5 and inside["z1"] - inside["z0"] < 10.02
    assert clear["shapes"] == [("rect", 200, 9, 218, 45)] and (clear["z0"], clear["z1"]) == (0.0, 10.0)
