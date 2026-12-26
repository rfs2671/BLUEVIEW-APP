"""One checked door for every place that lays one sheet over another, and one read of a page however many ask for it.

Generated sheets only. A position no second, independent reading proves is said to be so, and no number stands on it: no
apartment gets the item, no pipe is called checked, no sleeve is placed, no scale is borrowed."""
from __future__ import annotations

import ast
import copy
import sys
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from lib import plan_align as AL  # noqa: E402
from lib import plan_clash as C  # noqa: E402
from lib import plan_model3d as M  # noqa: E402
from lib import plan_once as ONCE  # noqa: E402
from lib import plan_page as PP  # noqa: E402
from lib import plan_sheet as PS  # noqa: E402
from lib import plan_sleeves as SL  # noqa: E402
from lib import plan_structural as ST  # noqa: E402
from lib import plan_takeoff as TK  # noqa: E402
from lib import plan_takeoff_trades as TT  # noqa: E402
from lib import plan_text as PT  # noqa: E402
from lib import plan_wall_legend as WL  # noqa: E402
from tests import test_clash_pairs_runs_sensitivity as T  # noqa: E402
from tests.test_sheets_are_laid_over_each_other_at_any_scale import Building, sheet, true_error_in  # noqa: E402

RAW = {"register", "register_offset", "best_translation"}


# ── the door ───────────────────────────────────────────────────────────────

def _calls(tree):
    """(function name, call) of every call by name or attribute, with the innermost enclosing function."""
    out = []

    def walk(node, fn):
        for c in ast.iter_child_nodes(node):
            inner = c.name if isinstance(c, (ast.FunctionDef, ast.AsyncFunctionDef)) else fn
            if isinstance(c, ast.Call):
                f = c.func
                name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else None
                on = f.value.id if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) else None
                out.append((inner, name, on, c.lineno))
            walk(c, inner)
    walk(tree, None)
    return out


def test_no_reader_lays_a_sheet_with_the_raw_offset_rule():
    """The raw rule is only ever handed to plan_align as its `census`. A new caller of it fails here by name."""
    allowed = {("plan_stacks", "_census_pair"), ("plan_sheet", "register"), ("plan_sheet", "register_offset"),
               ("plan_sleeves", "reg_fn")}         # reg_fn: a caller's own rule, given by argument
    bad = []
    for f in sorted((BACKEND / "lib").glob("plan_*.py")):
        for fn, name, on, line in _calls(ast.parse(f.read_text(encoding="utf-8"))):
            if name in RAW and on in (None, "PS", "plan_sheet", "_ps", "ps") and (f.stem, fn) not in allowed:
                bad.append(f"{f.name}:{line} {fn} calls {name}")
    assert bad == []


def _sheets(seed, other=None, dx=140.0, dy=-60.0):
    b = Building(seed)
    A, pa = sheet(b.arch_inches(), 1.5)
    S, ps = sheet(other if other is not None else b.struct_inches(), 1.5, (300.0 + dx, 200.0 + dy))
    return A, S, pa, ps


@pytest.mark.parametrize("seed", range(5))
def test_the_shift_only_door_proves_a_true_pair_and_never_moves_it(seed):
    A, S, _a, _s = _sheets(seed)
    raw = PS.register_offset(A, S)
    got = AL.checked_shift(A, S, census=PS.register_offset)
    assert (got["dx"], got["dy"], got["usable"]) == (raw["dx"], raw["dy"], raw["usable"])
    assert got["usable"] and got["independently_confirmed"] and AL.not_proven(got) is None


def test_a_refused_offset_is_never_placed_another_way():
    """Two scales: register_sheets lines them up by ratio, a reader that only shifts must be told no."""
    b = Building(2)
    A, _ = sheet(b.arch_inches(), 1.5)
    S, _ = sheet(b.struct_inches(), 1.125)
    A["pt_per_in"], S["pt_per_in"] = 1.5, 1.125
    assert AL.register_sheets(A, S, census=PS.register_offset, walls_follow=True)["usable"]
    assert not AL.checked_shift(A, S, census=PS.register_offset)["usable"]


def test_two_proven_scales_that_differ_are_refused_whatever_the_count_says():
    A, S, _a, _s = _sheets(1)
    A["pt_per_in"], S["pt_per_in"] = 1.5, 1.125
    got = AL.checked_shift(A, S, census=lambda a, o: {"usable": True, "dx": 140.0, "dy": -60.0})
    assert not got["usable"] and "different scales" in got["refused"]


@pytest.mark.parametrize("seed", range(4))
@pytest.mark.parametrize("wrong", ["one bay over", "mirrored", "another building"])
def test_a_wrong_position_the_count_accepts_is_never_proven(seed, wrong):
    """The count is forced to accept a wrong position (its worst case): the drawings must not prove it."""
    b = Building(seed)
    A, _pa = sheet(b.arch_inches(), 1.5)
    if wrong == "one bay over":
        other, off = b.struct_inches(), (140.0 + 180 * 1.5, -60.0)
    elif wrong == "mirrored":
        other = [(b.W - x0, y0, b.W - x1, y1) for x0, y0, x1, y1 in b.struct_inches()]
        off = (140.0, -60.0)
    else:
        other, off = Building(seed + 50).struct_inches(), (140.0, -60.0)
    S, _ps = sheet(other, 1.5, (440.0, 140.0))
    got = AL.checked_shift(A, S, census=lambda a, o: {"usable": True, "dx": off[0], "dy": off[1], "anchor_fraction": 0.2})
    assert not (got["usable"] and got["independently_confirmed"]), got


@pytest.mark.parametrize("dim,cell", [(2, 2.0), (1, 1.0)])
def test_the_best_shifts_are_the_means_of_the_fullest_cells(dim, cell):
    """Only the best cells' votes are averaged; the answer is the plain one: every cell averaged, then sorted."""
    r = np.random.default_rng(dim)
    for n, spread in ((40, 20.0), (30_000, 60.0), (30_000, 9000.0)):
        T, W = r.normal(0, spread, (n, dim)), r.uniform(1, 40, n) if dim == 1 else None
        w, C, S = np.ones(n) if W is None else W, [], []
        for off in (0.0, cell / 2):
            _u, inv = np.unique(np.floor((T + off) / cell), axis=0, return_inverse=True)
            s = np.bincount(inv.ravel(), weights=w)
            C.append(np.stack([np.bincount(inv.ravel(), weights=w * T[:, i]) / s for i in range(dim)], 1))
            S.append(s)
        C, S, want = np.vstack(C), np.concatenate(S), []
        for i in np.argsort(-S, kind="stable"):
            if len(want) < 12 and all(np.abs(C[i] - p).max() > AL.DISTINCT_IN for p in want):
                want.append(C[i])
        got = AL._peaks(T, W, cell=cell)
        assert len(got) == len(want) and np.allclose(got, want, atol=1e-9)


def test_the_verdict_is_worked_out_once_for_one_pair():
    A, S, _a, _s = _sheets(3)
    AL._VERDICTS.clear()
    real, n = AL._confirm, []
    with patch.object(AL, "_confirm", lambda *a, **k: n.append(1) or real(*a, **k)):
        one = AL.checked_shift(A, S, census=PS.register_offset)
        two = AL.checked_shift(copy.deepcopy(A), copy.deepcopy(S), census=PS.register_offset)
        assert len(n) == 1 and one == two
        S2 = dict(S, segs=S["segs"][:-1])           # one line fewer is another drawing
        AL.checked_shift(A, S2, census=PS.register_offset)
        assert len(n) == 2


# ── what stands on it ──────────────────────────────────────────────────────

UNPROVEN = {"usable": True, "dx": 5.0, "dy": 5.0, "independently_confirmed": False, "confirmation": "thin evidence"}


def test_what_counts_as_proof():
    assert AL.not_proven(UNPROVEN) and "thin evidence" in AL.not_proven(UNPROVEN)
    assert AL.not_proven(dict(UNPROVEN, independently_confirmed=True)) is None
    assert AL.not_proven(dict(UNPROVEN, wall_check=True)) is None       # the structure stands in the architect's walls
    assert AL.not_proven(dict(UNPROVEN, wall_check=False, wall_share_best=0.1))
    assert AL.not_proven({"usable": True, "dx": 1.0}) == AL.PROOF_NOT_RECORDED      # a row stored before the proof was recorded


@pytest.mark.parametrize("proven", [True, False])
def test_an_item_on_an_unproven_position_is_counted_and_in_no_apartment(proven):
    class Page:
        drawings, words, width, height, rotation = [], [], 2592.0, 1728.0, 0

    class Unit:
        def __init__(self, *a, **k):
            pass

        def unit_of_normal(self, x, y):
            return "1A", "inside"
    arch, mech = _sheets(1)[:2]
    for s in (arch, mech):
        s.update(att=[], words=[], page=(2592.0, 1728.0), rotation=0)
    sheets = {"a": arch, "m": mech}
    a_pg, m_pg = Page(), Page()
    a_pg.n, m_pg.n = "a", "m"
    space = {"units": {"1A": 1}, "lo": (0, 0), "cell_pt": 3.0, "refused": [], "tags": {}, "incomplete": {}, "ratio": {},
             "method": "stub", "fallback_reason": None}
    with patch.object(TK.plan_ocr, "probe", lambda: (True, "")), patch.object(TK, "load_sheet", lambda pg: sheets[pg.n]), \
            patch.object(TK, "symbol_objects", lambda pg: []), patch.object(TK, "Units", Unit), \
            patch.object(TK, "plan_unit_tags", lambda *a, **k: {"1A": (1.0, 1.0)}), \
            patch.object(TK, "located_labels", lambda *a, **k: [("EF-1", 500.0, 400.0)]), \
            patch.object(TK, "label_boxes", lambda *a, **k: []), \
            patch.object(TK.psym, "symbol_at_label", lambda *a, **k: ((505.0, 405.0), 4)), \
            patch.object(TK, "register_offset", lambda a, m: {"usable": True, "dx": 0.0, "dy": 0.0}), \
            patch.object(AL, "_checked", lambda old, a, b, *_floors: dict(old, independently_confirmed=proven, confirmation="thin evidence")):
        got = TK.run_takeoff(a_pg, m_pg, ["EF-1"], {}, ["1A"], 56.0, reads=[], space=space)
    assert got["total"] == 1 and got["by_tag"] == {"EF-1": 1}
    rec = got["records"][0]
    if proven:
        assert rec["unit"] == "1A" and got["registration"]["usable"]
    else:
        assert rec["unit"] is None and got["per_unit"] is None
        assert "not proven by a second, independent reading" in rec["reason"]


def test_a_pipe_on_an_unproven_position_is_not_checked():
    bad = dict(T.GOOD, independently_confirmed=False, confirmation="thin evidence")
    ok = C.check_gated(T.srows(), T.plumbing(), T.pages())
    assert ok["flags"] or ok["within_tolerance"]
    got = C.check_gated(T.srows(), T.plumbing(reg=bad), T.pages())
    assert got["flags"] + got["within_tolerance"] == []
    why = [n["reason"] for n in got["not_checked"] if n["what"] == "plumbing pair"]
    assert len(why) == 1 and "not proven by a second, independent reading" in why[0]
    # the structure's own second proof is its walls standing in the architect's: thin linework alone does not refuse it
    assert C.check_gated(T.srows(reg=bad), T.plumbing(), T.pages())["flags"] == ok["flags"]


def test_the_model_and_the_trade_takeoff_read_the_same_proof():
    good = {k: v for k, v in T.GOOD.items() if not k.startswith("wall_")}
    assert M.floors_problem(good) is None and TT.registration_ok(good)[0]
    bad = dict(good, independently_confirmed=False)
    assert "not proven" in M.floors_problem(bad) and "not proven" in TT.registration_ok(bad)[1]


def test_a_storey_set_on_an_unproven_position_says_so():
    base = {"page_id": "b", "sheet_number": "A-101", "level": "FLOOR_1"}
    page = {"page_id": "p", "sheet_number": "A-102", "level": "FLOOR_2"}
    row = M._reg_row("t", page, base, False, usable=True, dx=1.0, dy=2.0, reg=UNPROVEN, project_id="p", company_id="c")
    assert row["position_not_proven"]
    assert len(M.position_sentences([row])) == 1 and "A-102" in M.position_sentences([row])[0]
    sure = M._reg_row("t", page, base, False, usable=True, dx=1.0, dy=2.0, reg=dict(UNPROVEN, independently_confirmed=True),
                      project_id="p", company_id="c")
    assert "position_not_proven" not in sure and M.position_sentences([sure]) == []


def test_a_sleeve_on_an_unproven_position_is_not_placed():
    reg = AL.proven_shift({"name": "A-101"}, {"name": "SL-1"}, census=lambda a, o: {"usable": True, "dx": 1.0, "dy": 1.0})
    assert not reg["usable"] and "not proven" in reg["refused"]      # no linework on either: nothing proves it
    read = {"sleeves": [{"x": 10.0, "y": 10.0, "r": 4.0, "kind": "round", "colour": (0, 0, 0)}]}
    row = SL.sleeve_rows({}, {}, "t", "1", read, reg, 1.0, 1.5)[0]
    assert row["footprint_arch"] is None and "not proven" in row["placement_refused"]


# ── read once ──────────────────────────────────────────────────────────────

def _pdf(path: Path, words, paths=400):
    """A one-page PDF: `paths` stroked lines and boxes, with the words between them."""
    body = ["0.5 w"]
    for i in range(paths):
        body.append(f"{10 + i} 20 m {12 + i} 300 l 40 {i % 90} m 60 {i % 90} 70 80 90 {i % 90} c h S {i} 5 7 9 re f")
        if i % 40 == 0 and i // 40 < len(words):
            body.append(f"BT /F1 10 Tf 50 {700 - 14 * (i // 40)} Td ({words[i // 40]}) Tj ET")
    s = "\n".join(body).encode()
    objs = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
            b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
            b"<</Length %d>>stream\n" % len(s) + s + b"\nendstream", b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    out, at = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        at.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    x = len(out)
    out += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % a for a in at)
    path.write_bytes(out + b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % x)
    return str(path)


WORDS = ["WALL TYPES", "TYPE 1 STUD WALL", "2 HOUR RATED", "5/8 GYP. BD.", "WALL TYPE 2"]


def test_a_text_only_parse_reads_the_same_words_and_lines(tmp_path):
    import pdfplumber
    f = _pdf(tmp_path / "a.pdf", WORDS)
    with pdfplumber.open(f) as pdf:
        full = PP._word_boxes_by_direction(pdf.pages[0])
        assert len(pdf.pages[0].lines) + len(pdf.pages[0].curves) + len(pdf.pages[0].rects) > 400
    with pdfplumber.open(f) as pdf:
        page = PT.text_only(pdf.pages[0])
        assert PP._word_boxes_by_direction(page) == full and len(full) == 15
        assert page.lines + page.curves + page.rects == []
    L = PT.page_layout_at(f, 1, with_tables=False)
    want = [(t, tuple(bb)) for b in L["blocks"] for t, bb in zip(b["lines"], b["line_bboxes"])]
    assert PT.text_lines_at(f, 1) == want and want


def test_what_is_written_in_a_string_or_a_picture_is_never_taken_for_a_path():
    keep = [b"BT /F1 9 Tf 1 0 0 1 50 60 Tm (10 20 m ) Tj ET", b"[(A) -20 (3 4 l ) 5 (B)] TJ", b"(a \\) 1 2 m (in 3 4 l ) 5 6 l ) Tj",
            b"<0a 1 2 > Tj", b"BI /W 2 /H 1 ID 1 2 m 3 4 l  EI", b"1 0 0 1 5 6 cm", b"[3 3] 0 d", b"0.1 0.2 0.3 rg", b"/P1 h2 gs"]
    drawn = b" 1 2 m 3 -4.5 l .5 1 2 3 4 5 c 1 2 3 4 v 1 2 3 4 y h 0 0 9 9 re "
    got = PT.without_paths(drawn.join([b"q "] + keep + [b" Q"]))
    assert b"".join(got.split()) == b"".join(b" ".join([b"q "] + keep + [b" Q"]).split())


def test_the_sets_legend_is_read_once_per_file_content(tmp_path):
    f = _pdf(tmp_path / "a.pdf", WORDS)
    page = {"page_number": 1, "sheet_number": "A-500", "sheet_title": "WALL TYPES"}
    WL._ENTRIES.clear()
    n = []

    def entries(lines, sheet, number):
        n.append(sheet)
        return [WL.Entry(tag="1", sheet=sheet, page=number, title="TYPE 1", bbox=(0.0, 0.0, 9.0, 9.0))]
    with patch.object(WL, "entries", entries):
        first = WL.read_set([page], lambda p: PP.PlanPage(f, 1))
        first[0][0].thick_in = 99.0                   # settling the first reader's copy changes no one else's
        again = WL.read_set([page], lambda p: PP.PlanPage(f, 1))
        assert n == ["A-500"] and again[0][0].thick_in is None
        _pdf(tmp_path / "a.pdf", WORDS + ["REVISED"])  # the file is issued again: read again
        WL.read_set([page], lambda p: PP.PlanPage(f, 1))
        assert len(n) == 2


def test_one_plans_walls_are_read_once_for_every_sheet_laid_on_it(tmp_path):
    f = _pdf(tmp_path / "a.pdf", WORDS)
    ST._BODIES.clear()
    n = []
    walls = {"walls": [{"pieces": [(0.0, 0.0, 10.0, 2.0)]}], "columns": []}
    with patch("lib.plan_walls.floor_walls", lambda *a, **k: n.append(k) or copy.deepcopy(walls)):
        a = ST.arch_bodies(PP.PlanPage(f, 1))
        a["walls"].clear()
        assert len(ST.arch_bodies(PP.PlanPage(f, 1))["walls"]) == 1 and len(n) == 1
    with patch("lib.plan_walls.floor_walls", side_effect=RuntimeError("x")):
        ST._BODIES.clear()
        assert "wall reader failed" in ST.arch_bodies(PP.PlanPage(f, 1))["why"]
    with patch("lib.plan_walls.floor_walls", lambda *a, **k: copy.deepcopy(walls)):
        assert ST.arch_bodies(PP.PlanPage(f, 1))["walls"]          # a failure is never kept


def test_the_walls_the_pass_already_read_are_handed_to_the_structure_step(tmp_path):
    from lib import plan_glyph_pass as GP
    f = _pdf(tmp_path / "a.pdf", WORDS)
    row = {"page_id": "p", "sheet_number": "A-101", "sheet_title": "FIRST FLOOR PLAN", "level": "FLOOR_1"}
    n = []
    got = {"walls": [{"pieces": [(0.0, 0.0, 10.0, 2.0)]}], "columns": []}

    def walls(page, **k):
        n.append(k)
        return copy.deepcopy(got)
    for answers, reads in ((None, 1), ({"A-X": "yes"}, 2)):       # walls read with a person's layer answers are another reading
        ST._BODIES.clear()
        n.clear()
        with patch("lib.plan_walls.floor_walls", walls), patch("lib.plan_walls.wall_rows", lambda *a, **k: []):
            GP.floor_wall_rows([], lambda p: PP.PlanPage(f, 1), others=[row], layer_answers=answers)
            assert len(ST.arch_bodies(PP.PlanPage(f, 1), (), "FIRST FLOOR PLAN")["walls"]) == 1
        assert len(n) == reads


def test_a_part_of_a_page_is_never_taken_for_the_page(tmp_path):
    from lib.plan_sheet_roles import MaskedPage
    pg = PP.PlanPage(_pdf(tmp_path / "a.pdf", WORDS), 1)
    assert ONCE.page_key(pg) and ONCE.page_key(MaskedPage(pg, (0, 0, 9, 9), [])) is None


def test_the_store_is_bounded():
    s = ONCE.Once(2)
    for i in range(5):
        assert s.get(i, lambda i=i: i) == i
    assert len(s._d) == 2 and s.get(None, lambda: "never kept") == "never kept" and len(s._d) == 2


def test_no_page_request_reads_a_drawing_for_this():
    """The structure step and the legend read run in the background pass only."""
    src = (BACKEND / "server.py").read_text(encoding="utf-8")
    fns = {fn for fn, name, _on, _l in _calls(ast.parse(src))
           if name in ("structure_pass", "read_set", "arch_bodies", "run_tracks", "checked_shift", "proven_shift", "register_sheets")}
    refs = [n for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Attribute) and n.attr == "structure_pass"]
    assert fns == set() and len(refs) == 1          # handed to a thread by the pass, called nowhere else
    body = src[src.index("async def _plan_glyph_pass"):]
    assert "_clash.structure_pass" in body


@pytest.mark.parametrize("vouched, apart, sister_at, taken", [
    (True, False, 0.0, True),         # the walls vouched for a near miss and the wall check did not hold: the sister is still asked
    (False, False, 0.0, True),        # as she is when nothing vouched for it
    (True, True, 0.0, False),         # the structure stands plainly elsewhere: nobody is asked
    (True, False, 40.0, False)])      # the sister puts it somewhere else
def test_a_near_miss_the_wall_check_refused_is_still_put_to_the_sister(tmp_path, vouched, apart, sister_at, taken):
    f = _pdf(tmp_path / "a.pdf", WORDS)
    pages = [{"page_id": s, "file_id": "f", "file_name": "a.pdf", "page_number": 1, "track": "filed", "sheet_number": s, "sheet_title": t}
             for s, t in (("A-101.00", "FIRST FLOOR PLAN"), ("A-102.00", "SECOND FLOOR PLAN"),
                          ("S-101.00", "FIRST FLOOR FRAMING PLAN"), ("S-102.00", "SECOND FLOOR FRAMING PLAN"))]
    own = {"usable": False, "refused": "x", "dx": 100.0, "dy": 50.0, "ratio": 1.0, "rotation": 0, "max_in": 0.5, "proven_by": "evidence",
           "open": {"ppi": 1.5, "hand": None, "lot_in": 0.0, "agree": 0.58, "reach": 1.0}}
    good = dict({k: v for k, v in own.items() if k != "open"}, usable=True, refused=None, name="S-102")
    asked = iter([own, good])
    told = {"wall_share_best": 0.9, "wall_share_second": 0.1, "wall_length_pt": 9.0}

    def check(elements, sheet, rg):
        ok = rg.get("confirmed_by") != "walls" and bool(rg.get("usable"))
        return dict(told, ok=ok, why=None if ok else "the walls do not choose", **({"apart": [1]} if apart and not ok else {}))
    vouch = lambda els, a, rg: dict(rg, usable=True, refused=None, confirmed_by="walls") if vouched and not rg["usable"] else rg      # noqa: E731
    at = {"name": "S-102.00", "at": (100.0 + sister_at, 50.0), "text": "S-102.00 stands in the walls of A-102.00"}
    with patch.object(ST, "register_pair", lambda *a, **k: dict(next(asked))), patch.object(ST, "walls_prove", vouch), \
            patch.object(AL, "rechecked", lambda rg, *a: rg), patch.object(ST, "read_structure", lambda *a, **k: {"elements": [], "notes": [], "unassigned_tags": []}), \
            patch.object(ST, "arch_bodies", lambda *a: {"ppi": 1.5, "walls": [], "columns": [], "why": None}), \
            patch("lib.plan_lineup.at_one_scale", lambda rg, *a: rg), patch.object(ST, "wall_check", check), \
            patch.object(ST, "neighbour_position", lambda *a, **k: dict(at)):
        out = ST.run_track(pages, lambda p: PP.PlanPage(f, 1), track="filed")
    pair = {q["s"]: q for q in out["summary"]["pairs"]}["S-101.00"]
    assert (pair["registration"].get("witness") == AL.SISTER and bool(pair["registration"]["usable"])) is taken, pair
