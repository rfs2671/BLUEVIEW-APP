"""What the columns and walls are made of is said only when the drawings show it; a wall outline is a wall only where it encloses one; the reader's
words judge no place, claim no comparison that was not made, and never repeat the program's own text."""
import io
import os
import re
import sys
from datetime import datetime, timezone

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from lib import plan_clash as C  # noqa: E402
from lib import plan_structural as T  # noqa: E402

BLACK, GREY = (0, 0, 0), (152, 152, 152)
PPI = {'1/4"': 1.5, '3/16"': 1.125, '1/8"': 0.75}


class Page:
    def __init__(self, drawings, words, w=2592.0, h=1728.0):
        self.drawings, self.width, self.height = drawings, w, h
        self.words = [(t, x, y) for t, x, y in words]
        self.directed_words = [(t, x, y, "ltr") for t, x, y in words]

    def close(self):
        pass


def path(pts, layer, width=0.84, colour=BLACK, close=True):
    n = len(pts)
    return {"items": [("l", pts[i], pts[(i + 1) % n]) for i in range(n if close else n - 1)], "layer": layer, "filled": False, "colour": colour,
            "width": width, "rect": (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts))}


def box(x, y, w, h, layer, **kw):
    return path([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], layer, **kw)


def scale_words(s):
    return [("SCALE:", 300, 1500), (s, 340, 1500), ("=", 360, 1500), ("1'-0\"", 380, 1500)]


BARS = [("#5@12\"", 500 + 60 * i, 400) for i in range(4)] + [("4-#5", 500 + 60 * i, 430) for i in range(3)]
STUDS = [("6J16", 500 + 60 * i, 400) for i in range(4)]


def frame(layer, words, s='1/4"', ell=False):
    """Six 12x24 columns and one 10 in wall (or an L of two) on one named layer."""
    k = PPI[s]
    dr = [box(500 + 200 * i, 600, 12 * k, 24 * k, layer) for i in range(6)]
    if ell:
        t, a, b = 10 * k, 200 * k, 100 * k
        dr.append(path([(600, 900), (600 + a, 900), (600 + a, 900 + t), (600 + t, 900 + t), (600 + t, 900 + b), (600, 900 + b)], layer))
    else:
        dr.append(box(600, 900, 200 * k, 10 * k, layer))
    return Page(dr, scale_words(s) + words)


# ── the material ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("s", list(PPI))
@pytest.mark.parametrize("layer", ["SET_CONCRETE_COLUMN_WALL", "X-REF|SET_CONCRETE_COLUMN_WALL", "S-CONC-WALL", "S-CONC-COLS", "CONCRETE WALLS"])
def test_a_layered_concrete_plan_is_read_as_concrete_with_its_real_sizes(s, layer):
    got = T.read_structure(frame(layer, BARS, s))["elements"]
    assert sum(e["element"] == "column" for e in got) == 6 and sum(e["element"] == "shear_wall" for e in got) == 1
    assert T.material_of(got) == "concrete"
    assert {round(e["attrs"]["thickness_in"]) for e in got} == {12, 10}


@pytest.mark.parametrize("s", list(PPI))
def test_a_concrete_l_wall_is_its_two_limbs(s):
    got = [e for e in T.read_structure(frame("SET_CONCRETE_COLUMN_WALL", BARS, s, ell=True))["elements"] if e["element"] == "shear_wall"]
    assert len(got) == 2 and all(round(e["attrs"]["thickness_in"]) == 10 for e in got)


def test_a_steel_stud_plan_on_a_layer_called_concrete_stays_steel():
    got = T.read_structure(frame("X-REF|SET_CONCRETE_COLUMN_WALL", STUDS))["elements"]
    assert T.material_of(got) == "steel studs"
    assert not any((e.get("attrs") or {}).get("material") == "concrete" for e in got)


def test_a_layer_name_alone_shows_no_material():
    assert T.material_of(T.read_structure(frame("SET_CONCRETE_COLUMN_WALL", []))["elements"]) is None


def struct_row(**attrs):
    return {"element": "wall", "polygon_a": [[0, 0], [90, 0], [90, 9], [0, 9]], "attrs": attrs, "track": "t", "evidence": {}, "level": "FLOOR_1"}


STUD = dict(struct_row(length_in=120, thickness_in=6, system="cfs_braced_frame"), element="braced_frame")


@pytest.mark.parametrize("rows, words", [([struct_row()], "could not tell what the columns and walls are made of"), ([STUD], "framed in steel studs")])
def test_the_structure_comparison_names_a_material_only_when_it_is_shown(rows, words):
    out = " ".join(str(r) for r in C.plan_differences({"t": {"rows": rows, "summary": {}}}, [("t", [])], lambda p: None))
    assert words in out
    assert ("not poured concrete" in out) == (rows == [STUD])


@pytest.mark.parametrize("rows, steel", [([], False), ([struct_row()], False), ([STUD], True)])
def test_the_standing_limits_name_steel_studs_only_when_they_are_shown(rows, steel):
    said = " ".join(l["why"] for l in C.limits_for(rows))
    assert ("steel studs" in said) == steel


def summary(**kw):
    return dict({"record_type": "clash_summary", "emit_version": C.EMIT_VERSION, "computed_at": "2026-01-01T00:00:00+00:00", "summary": {}}, **kw)


@pytest.mark.parametrize("rows", [[], [{"record_type": "clash_failed", "failed_at": "2026-01-02T00:00:00", "reason": "x"}], [summary(emit_version=1)], [summary(emit_version=None)]])
def test_a_check_that_did_not_run_says_only_that_nothing_was_compared(rows):
    out = C.route_payload(rows)
    assert out["status"] == "not_ready" and out["items"] == []
    assert [n["line"].startswith("Nothing was compared") for n in out["not_checked"]] == [True]
    assert not re.search(r"steel|stud|braced|lined up|roof", str(out["not_checked"]))


# ── a wall outline ─────────────────────────────────────────────────────────

GRID = [path([(200, 150), (2000, 150)], "S-GRID", close=False), path([(200, 1300), (2000, 1300)], "S-GRID", close=False), path([(300, 100), (300, 1350)], "S-GRID", close=False)]


def outline(shape, x, y, w, h, t):
    if shape == "room":
        return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
    if shape == "L":
        return [(x, y), (x + w, y), (x + w, y + t), (x + t, y + t), (x + t, y + h), (x, y + h)]
    return [(x, y), (x + w, y), (x + w, y + h), (x + w - t, y + h), (x + w - t, y + t), (x + t, y + t), (x + t, y + h), (x, y + h)]


@pytest.mark.parametrize("layer", ["A-WALL", "X-REF|A-WALL", "XR PLAN|A-WALL-EXT", "S-WALL"])
@pytest.mark.parametrize("shape, limbs", [("room", 0), ("L", 2), ("U", 3)])
def test_an_outline_is_a_wall_only_where_it_encloses_one(layer, shape, limbs):
    pg = Page(GRID + [path(outline(shape, 700, 400, 400, 300, 9), layer)], STUDS + [("SW", 690, 500), ("3", 702, 500)])
    got = T.read_elements(pg)
    walls = [e for e in got["elements"] if e["element"] not in ("post", "beam", "header", "joist_bay", "joist_span")]
    assert len(walls) == (0 if "A-WALL" in layer else limbs)      # the architect's plan seen through is no structure
    assert all(min(e["attrs"]["length_in"], e["attrs"]["thickness_in"]) <= 8 for e in walls)
    tagged = [e for e in walls if e["tag"]]
    if "A-WALL" in layer or shape == "room":
        assert not tagged and [u["tag"] for u in got["unassigned_tags"]] == ["SW 3"]


def test_a_mark_goes_to_the_braced_wall_and_not_to_the_architects_wall_beside_it():
    brace = [path([(703, 400 + 9 * k), (712, 409 + 9 * k)], "S-HATCH", close=False) for k in range(20)] + \
            [path([(703, 409 + 9 * k), (712, 400 + 9 * k)], "S-HATCH", close=False) for k in range(20)]
    pg = Page(GRID + [box(690, 380, 9, 260, "X-REF|A-WALL"), box(703, 400, 9, 189, "S-WALL")] + brace, STUDS + [("SW", 680, 500), ("3", 688, 500)])
    it, = [e for e in T.read_elements(pg)["elements"] if e["tag"]]
    assert it["element"] == "shear_wall" and T._bbox(it["polygon"])[0] == 703


def test_a_mark_that_was_not_placed_is_named():
    rows = C.unplaced_marks({"t": {"summary": {"pairs": [{"s": "S-104.00", "unassigned_tags": [{"tag": "SW 3"}, {"tag": "SW 1"}]}]}}})
    assert len(rows) == 1 and "SW 1, SW 3 on S-104" in rows[0]["what"] and rows[0]["state"] == "not_compared"


# ── the words ──────────────────────────────────────────────────────────────

VERDICT = re.compile(r"\b(probably|fine|ok|okay|all clear|safe|no problem)\b", re.I)


def item(status, **kw):
    return dict({"status": status, "track": "t", "level": "FLOOR_2", "where": "Near the stair", "a": "Pipe CW-2", "b": "Shear wall SW 3", "overlap_in": 1.0,
                 "residual_in": 0.5, "note": "n"}, **kw)


def book(**kw):
    from openpyxl import load_workbook
    pay = dict({"status": "ready", "computed_at": "2026-01-01T00:00:00", "summary": {}, "items": [], "inconsistencies": [], "not_checked": []}, **kw)
    return load_workbook(io.BytesIO(C.xlsx_bytes(pay, project_name="p")))


def text(wb):
    return " | ".join(str(c) for ws in wb for r in ws.iter_rows(values_only=True) for c in r if c)


@pytest.mark.parametrize("status", [C.STATUS_WITHIN, C.STATUS_FLAG, C.STATUS_DIFF, "anything"])
def test_no_place_is_judged_fine_in_the_workbook(status):
    wb = book(items=[item(status), item(status, title="A pipe at a wall", story=["It is drawn at the wall.", "Check on site which drawing is right."])])
    assert not VERDICT.search(text(wb))
    acts = [r[3] for r in wb["Problems to check"].iter_rows(values_only=True) if r[3] and r[3] != "What to do"]
    assert acts[1:] == (["Check on site which drawing is right"] if status == C.STATUS_WITHIN else acts[:1])


def test_no_sentence_of_the_check_judges_a_place_fine():
    lib = os.path.join(os.path.dirname(__file__), "..", "lib")
    for f in sorted(os.listdir(lib)):
        if f.startswith("plan_clash") and f.endswith(".py"):
            src = open(os.path.join(lib, f), encoding="utf8").read()
            assert not re.search(r"probably fine", src, re.I), f


def test_the_workbook_says_what_the_list_is_about_in_words_true_of_every_place():
    t = text(book(items=[item("flag")]))
    assert C.PROBLEMS_MEANING in t and "Pipes that run through walls" not in t


@pytest.mark.parametrize("comparisons, calm", [(None, False), ([], False), ([{"track": "t", "done": []}], False), ([{"track": "t", "done": ["pipes against columns"]}], True)])
def test_an_empty_workbook_is_calm_only_about_what_was_compared(comparisons, calm):
    t = text(book(**({} if comparisons is None else {"comparisons": comparisons})))
    assert ("No place to check was found in what was compared" in t) == calm
    assert ("does not show that any drawings were compared" in t) == (not comparisons)          # an older list without the record
    assert ("The drawings were not compared, so nothing is known about them" in t) == (bool(comparisons) and not calm)


def test_the_programs_arithmetic_never_reaches_a_reader():
    s = {"text": "At 3-sigma of the registration residual, 4 of the places would stay flags", "flag_items_worst_case": 6, "flag_items_at_k_sigma": 5,
         "tolerance_items_that_would_flip_to_flags": 1, "flag_entries_worst_case": 9}
    out = C.route_payload([summary(summary={"sensitivity": s})])
    assert out["summary"]["sensitivity"] == 3
    assert "sigma" not in str(out) and "residual" not in str(out["summary"])
    assert "Measure them on site" in C.close_line(3) and C.close_line(None) == ""


def test_a_sheet_says_with_what_it_was_compared_and_what_was_left():
    rows = [summary(),
            {"record_type": "clash_page", "track": "t", "page_id": "p1", "sheet": "P-1", "title": "X", "role": "plumbing", "state": "compared", "why": None,
             "checks": ["whether pipes stand in a corridor"], "missing": "it was not laid over the structural plans and the sleeve drawings"},
            {"record_type": "clash_page", "track": "t", "page_id": "p2", "sheet": "P-2", "title": "Y", "role": "plumbing", "state": "compared", "why": None, "checks": ["laid over S-2"]}]
    from openpyxl import load_workbook
    ws = load_workbook(io.BytesIO(C.xlsx_bytes(C.route_payload(rows), project_name="p")))["Details - Drawings"]
    got = {r[0]: r for r in ws.iter_rows(values_only=True)}
    assert got["P-1"][2] == "Compared in part" and "not laid over the structural plans" in got["P-1"][4] and "corridor" in got["P-1"][3]
    assert got["P-2"][2] == "Compared" and got["P-2"][3] == "laid over S-2" and got["P-2"][4] is None


def test_the_page_rows_know_which_sheets_lay_on_each_other():
    from lib import plan_clash_pages as P
    pages = [{"page_id": "a", "sheet_number": "A-101", "sheet_title": "1ST FLOOR PLAN"}, {"page_id": "s", "sheet_number": "S-101", "sheet_title": "1ST FLOOR FRAMING PLAN"},
             {"page_id": "p", "sheet_number": "P-101", "sheet_title": "1ST FLOOR PLUMBING PLAN"}, {"page_id": "q", "sheet_number": "P-102", "sheet_title": "2ND FLOOR PLUMBING PLAN"}]
    line = {"record_type": "clash_line", "state": "compared", "track": "t", "text": "drains", "page_ids": ["q"]}
    rows = {r["page_id"]: r for r in P.page_rows(pages=pages, page_tracks={p["page_id"]: "t" for p in pages}, used={("t", x) for x in "aspq"},
                                                 groups=[("t", {"a", "s", "p"})], lines=[line])}
    assert rows["p"]["checks"] == ["laid over A-101 and S-101"] and "missing" not in rows["p"]
    assert rows["q"]["checks"] == ["drains"] and "structural plans" in rows["q"]["missing"]


def test_the_stored_summary_time_is_kept():
    assert C.route_payload([summary(computed_at=datetime(2026, 1, 1, tzinfo=timezone.utc).isoformat())])["status"] == "ready"
