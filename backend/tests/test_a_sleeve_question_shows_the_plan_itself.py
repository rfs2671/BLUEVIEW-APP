"""A QUESTION ABOUT A PLACE SHOWS THE DRAWING: the plan that draws the pipe, cropped round it, ringed, with the note it prints, one page a place or riser
(lib.plan_sleeve_looks), over HTTP through the real app with only the database and the file store replaced. AND A FLOOR WHOSE WALLS WERE NOT READ HAS THE
ARCHITECT'S PLAN UNDER ITS HOLES (lib.plan_sleeve_under), in the PDF and on a layer of its own in the DXF, only where it is proven to lie there. Made-up building."""
from __future__ import annotations

import base64
import hashlib
import io
import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

import numpy as np
import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import server  # noqa: E402
import test_a_drop_is_always_on_the_sheet as DR  # noqa: E402
import test_sleeve_drawing_routes as R  # noqa: E402
import test_sleeve_shop_drawing_places as T  # noqa: E402
from lib import plan_sleeve_sheet as H  # noqa: E402
from lib import plan_sleeve_store as S  # noqa: E402
from lib import plan_sleeve_under as U  # noqa: E402
from lib import rate_limits  # noqa: E402

PPI = T.PPI
SAYS = "is shown for orientation only, not to scale off"
ROWS = [*DR.ROWS, T.riser("2", "S-7", "sanitary", 400, 150, '4" S'), T.ends("2", (300, 180, "vent", {}), (330, 180, "vent", {}))]


@pytest.fixture(autouse=True)
def fresh():
    for c in (server._SLEEVE_FLOORS, server._SLEEVE_SHEETS, server._SLEEVE_PICTURES, server._LOOK_WORDS):
        c.clear()
    rate_limits.reset_counter()


def held(rows=ROWS, structure=True):
    inp = {"plumbing": rows, "structure": [m for f in "123" for m in T.columns(f)] if structure else [], "scales": {f"A{f}": PPI for f in "123"}, "titles": {}, "grids": {f"S{f}": T.GRID for f in "123"},
           "shifts": [], "rules": [], "proofs": {}, "page_sizes": {}, "risers": DR.LOST}
    return dict(R.held(), data=S.pack(inp)), inp


# ── the picture of a question ──────────────────────────────────────────────

class Bucket:
    def __init__(self, data):
        self.data, self.asked = data, 0

    def get_object(self, Bucket, Key, **k):
        self.asked += 1
        return {"Body": io.BytesIO(self.data), "ContentLength": len(self.data)}


def drawings() -> bytes:
    """One file: the plumbing plans of three floors, each pipe a black ring with its printed note, the rooms in grey."""
    import fitz
    d = fitz.open()
    for f in "123":
        p = d.new_page(width=1000, height=600)
        for x in range(20, 1000, 60):
            p.draw_line((x, 20), (x, 580), color=(.7, .7, .7))
        for r in ROWS:
            if r["plumbing_page_id"] != f"P-10{f}":
                continue
            for x, y in [r["stack_at"]] if r["record_type"] == "stack" else [(s["x"], s["y"]) for s in r["symbols"]]:
                p.draw_circle((x, y), 2.5, color=(0, 0, 0), width=1)
            if r["record_type"] == "stack":
                p.insert_text((r["tag_at"][0], r["tag_at"][1]), (r["note_strokes"] or {"right": ["-"]})["right"][0], fontsize=7)
    return d.tobytes()


FILE = drawings()


def look(*calls, who="admin", rows=ROWS, bucket=None, pages=None, key="a"):
    rate_limits.reset_counter()
    server._SLEEVE_PICTURES.clear()
    db = R.db_with(held(rows)[0])
    listed = pages if pages is not None else [{"_id": f"P-10{f}", "file_id": "f1", "file_hash": f"looks{key}{hashlib.sha1(FILE).hexdigest()[:12]}", "page_number": int(f), "sheet_number": f"P-10{f}"} for f in "123"]
    with patch.object(server, "_glyph_pages", AsyncMock(return_value=([("filed", listed)], {"f1": {"r2_key": f"made-up/{key}.pdf"}}))), patch.object(server, "_r2_client", bucket or Bucket(FILE)), patch.object(server, "R2_BUCKET_NAME", "b"):
        return R.ask(db, who, *[("GET", c, None) for c in calls])


def picture(r):
    assert r.status_code == 200, r.text
    return np.asarray(Image.open(io.BytesIO(base64.b64decode(r.json()["image"].split(",", 1)[1]))).convert("RGB")).astype(int)


def shares(a):
    """(red of the rings, black of the plan's own ink, grey of its rooms), each a share of the picture."""
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    return ((r > 150) & (g < 80) & (b < 80)).mean(), ((r < 90) & (g < 90) & (b < 90)).mean(), ((abs(r - g) < 6) & (r > 150) & (r < 215)).mean()


@pytest.mark.parametrize("line", ["", "&line=drops"])
def test_the_pages_of_the_drops_are_the_plan_with_the_ring_and_the_note(line):
    floor, one, two, three, past = look("/2", *(f"/2/picture?view=drops&page={i}{line}" for i in (1, 2, 3, 4)))
    q, = [q for q in floor.json()["questions"] if q["kind"] == "drops"]
    assert [(p["floor"], p["sheet"], p["name"], p["n"]) for p in q["pages"]] == [("2nd floor", "P-102", "P-1", [1]), ("2nd floor", "P-102", "P-2", [2]), ("3rd floor", "P-103", "P-1", [3])]
    got = [picture(r) for r in (one, two, three)]
    for a in got:
        red, black, grey = shares(a)
        assert red > 0.002 and black > 0.0005 and grey > 0.002                         # dots on white paper have neither the plan's ink nor its rooms
    assert not np.array_equal(got[0], got[2]) and past.status_code == 404
    assert [r.json()["pages"] for r in (one, two, three)] == [3, 3, 3] and three.json()["title"] == "P-103, 3rd floor" and three.json()["draft"] == H.DRAFT


def test_every_other_question_about_a_place_has_its_page_too():
    floor, = look("/2")
    qs = {q["id"]: q for q in floor.json()["questions"] if q.get("pages")}
    assert {i.split(":")[0] for i in qs} >= {"ends", "pass", "drops"}
    for i, q in qs.items():
        a = look(f"/2/picture?view={q['kind']}&line={i}&page={len(q['pages'])}")[0]
        assert shares(picture(a))[0] > 0.001, i
    assert look("/2/picture?view=ends&line=nobody")[0].status_code == 404


def test_the_picture_is_for_who_may_see_the_drawing_and_says_when_the_file_is_away():
    assert look("/2/picture?view=drops", who="pm_here")[0].status_code == 200
    for who in ("pm_elsewhere", "other_company", "super", "cp", None):
        assert look("/2/picture?view=drops", who=who)[0].status_code in (401, 403, 404), who
    assert look("/2/picture?view=drops", pages=[])[0].status_code == 503

    class Away:
        def get_object(self, **k):
            raise OSError("away")
    r = look("/2/picture?view=drops", bucket=Away(), key="away")[0]
    assert r.status_code == 503 and "away" not in r.text


def test_an_app_from_before_still_has_its_one_picture_of_a_floor():
    r = look("/2/picture?view=ends", bucket=Bucket(b""))[0]
    assert r.status_code == 200 and r.json()["pages"] == 1


def test_a_pipe_of_the_floor_below_is_shown_on_the_plan_that_draws_it():
    """The note that calls it up stands on the floor below: so does the picture, and never the note's place on another sheet."""
    from lib import plan_sleeve_looks as LK
    rows = [T.riser("1", "S-3", "sanitary", 100, 100, '4" UP'), dict(T.riser("2", "S-3", "sanitary", 100, 100, '4" DN'), status="no_stack", at_arch=None, stack_at=None),
            T.riser("1", "S-1", "sanitary", 200, 100, '4" UP'), T.riser("2", "S-1", "sanitary", 200, 100, '4" DN')]
    docs = list(T.build(rows).values())
    d = next(d for d in docs if d["floor"]["key"] == "2")
    qs = [q for q in d["questions"] if q["id"].startswith("pass:")]
    assert qs
    for q in qs:
        p, = LK.pages(q, docs, d)
        assert (p["sheet"], p["page_id"], p["label"]) == ("P-101", "P-101", "the plan of the 1st floor")
    away = dict(qs[0], looks=[{k: v for k, v in dict(qs[0]["looks"][0], sheet="P-999").items() if k not in ("page", "title")}])
    p, = LK.pages(away, docs, d)
    assert p["sheet"] == d["frame"]["a_sheet"] and p["note"] is None and p["label"] == "2nd floor"


# ── the architect's plan under a floor whose walls were not read ───────────

def rooms(seed=3, n=60):
    """The walls of a made-up floor, lines of a page."""
    g = np.random.default_rng(seed)
    out = [np.array([[20.0, 20.0], [980.0, 20.0], [980.0, 560.0], [20.0, 560.0], [20.0, 20.0]])]
    for _ in range(n):
        x, y, w = g.uniform(30, 900), g.uniform(30, 500), g.uniform(20, 70)
        out += [np.array([[x, y], [x + w, y], [x + w, y + 30]]), np.array([[x, y + 3], [x + w - 3, y + 3]])]
    return out


def bare(under, rows=ROWS, **k):
    """The 2nd floor without a framing plan, drawn."""
    d = next(d for d in S.floors({**held(rows, structure=False)[1], "grids": {}}) if d["floor"]["key"] == "2")
    return d, S.drawn(d, under, {})


def words(pdf):
    import fitz
    return " ".join(" ".join(p.get_text() for p in fitz.open(stream=pdf, filetype="pdf")).split())


def paths(file):
    import ezdxf
    cad = ezdxf.read(io.StringIO(file.decode("ascii").replace("\r\n", "\n")))
    return {e.dxf.layer for e in cad.modelspace()}, [e for e in cad.modelspace().query("LINE") if "ARCHITECT" in e.dxf.layer], " ".join(t.dxf.text for t in cad.modelspace().query("TEXT"))


def test_the_plan_lies_under_the_holes_in_the_pdf_and_on_its_own_layer_with_the_sentence():
    from lib import plan_sleeve_dxf as X
    plan = U.pack(rooms())
    d, with_ = bare({"A2": plan})
    d, without = bare({})
    assert "A2" in S.under_ids(d)
    assert f"The architect's plan A-102 {SAYS}" in words(with_["pdf"]) and SAYS not in words(without["pdf"]) and "it was not kept with this reading" in words(without["pdf"])
    layers, lines, said = paths(X.dxf(d, None, {"A2": plan}))
    assert X.ORIENT in layers and len(lines) > 100 and SAYS in said
    assert X.ORIENT not in paths(X.dxf(d, None, {}))[0]
    s = d["sleeves"][0]                                                              # in the file the plan and the holes have one zero: a wall is as far from a hole as on the plan
    made, _n = H.plan_alone(d, {"A2": plan})
    (ox, oy), _z = X._zero(made)
    at = lambda p: ((made.at(p)[0] - ox) / PPI, (oy - made.at(p)[1]) / PPI)                                       # noqa: E731
    ends = [(p.x, p.y) for e in lines for p in (e.dxf.start, e.dxf.end)]
    assert s and all(min(abs(x - a) + abs(y - b) for x, y in ends) < 0.03 for a, b in map(at, rooms()[0]))


def test_both_files_have_it_over_http():
    doc = dict(held(structure=False)[0])
    kept = {"_id": "u1", "project_id": doc["project_id"], "record_type": S.R_UNDER, "track": "filed", "run": doc["run"], "page_id": "A2", "data": U.pack(rooms())}
    pdf, dxf, png = R.ask(R.db_with(doc, kept), "admin", *[("GET", f"/2/{x}", None) for x in ("sheet.pdf", "drawing.dxf", "picture")])
    assert [r.status_code for r in (pdf, dxf, png)] == [200] * 3
    assert SAYS in words(pdf.content) and len(paths(dxf.content)[1]) > 100 and (picture(png)[..., 0] < 250).mean() > 0.01


def test_a_question_may_have_more_than_two_hundred_pictures():
    """The 201st of a question that has fewer is not there (404); its number is never refused by itself."""
    got = R.ask(R.db_with(held(structure=False)[0]), "admin", ("GET", "/2/picture?view=drops&page=201", None), ("GET", "/2/picture?view=drops&page=0", None))
    assert [r.status_code for r in got] == [404, 422]


def test_a_floor_with_its_walls_stays_as_it_was():
    from lib import plan_sleeve_dxf as X
    d = next(d for d in S.floors(held()[1]) if d["floor"]["key"] == "2")
    u = {"A2": U.pack(rooms())}
    assert "A2" not in S.under_ids(d) and S.drawn(d, u, {})["pdf"] == S.drawn(d, {}, {})["pdf"] and X.dxf(d, None, u) == X.dxf(d)


@pytest.mark.parametrize("off, there", [((0.0, 0.0), True), ((9.0, 0.0), False), ((-6.0, 7.0), False), ((0.0, 30.0), False)])
def test_a_plan_whose_copy_lies_elsewhere_is_not_drawn_and_the_sheet_says_so(off, there):
    own = rooms()
    copy = [r + np.array(off) for r in own] + [r * 0.1 + 200 for r in own[:20]]          # and lettering the plan's lines were kept without
    d, made = bare({"A2": U.pack(own), "P-102": U.pack(copy)})
    text = words(made["pdf"])
    assert (SAYS in text) is there and ("do not fall on one another" in text) is not there
    plan = H._Plan(d, {"A2": U.pack(own), "P-102": U.pack(copy)})
    assert bool(plan.arch) is there and (there or plan.rooms is None)


@pytest.mark.parametrize("seed", range(6))
def test_the_proof_holds_for_any_plan_and_any_step(seed):
    own, g = rooms(seed + 10, 80), np.random.default_rng(seed)
    noise = [np.array([[x, y], [x + 4, y + 3]]) for x, y in g.uniform(20, 560, (150, 2))]
    assert U.lies_true(own + noise, own) and U.lies_true(own, own[:40])
    for _ in range(4):
        a, r = g.uniform(0, 6.283), g.uniform(5, 11)
        assert not U.lies_true([q + np.array([r * np.cos(a), r * np.sin(a)]) for q in own], own)


class Scan:
    """A scan of `rooms()`: thin lines, none of them quite black, on paper that is not quite white."""
    width, height, drawings = 1000.0, 600.0, []

    def __init__(self, dirt=0.0):
        self.dirt = dirt

    def render(self, clip, dpi):
        from PIL import ImageDraw
        im, k = Image.new("L", (1389, 833), 243), 1389 / 1000
        for r in rooms():
            ImageDraw.Draw(im).line([(x * k, y * k) for x, y in r], fill=40, width=1)
        a = np.asarray(im).copy()
        a[np.random.default_rng(3).random(a.shape) < self.dirt] = 90
        return Image.fromarray(a)


@pytest.mark.parametrize("off, there", [((0.0, 0.0), True), ((0.7, -0.7), True), ((9.0, 0.0), False), ((-6.0, 7.0), False), ((0.0, 30.0), False)])
def test_a_scan_is_proven_by_the_copy_on_the_sheet_as_a_plan_of_lines_is(off, there):
    for dirt in (0.0, 0.02):
        under = {"A2": U.plan(Scan(dirt)), "P-102": U.pack([r + np.array(off) for r in rooms()])}
        d, made = bare(under)
        text = words(made["pdf"])
        assert (SAYS in text) is there and ("do not fall on one another" in text) is not there
        plan = H._Plan(d, under)
        assert bool(plan.arch_picture) is there and (there or plan.rooms is None)


def test_a_scan_that_nothing_proves_is_not_drawn_and_the_sheet_says_so():
    d, made = bare({"A2": U.plan(Scan())})
    assert SAYS not in words(made["pdf"]) and "it is a scan, and no sheet that draws them has a copy of it" in words(made["pdf"]) and H._Plan(d, {"A2": U.plan(Scan())}).arch_picture is None
    dark = (np.zeros((833, 1389), np.uint8), (1000.0, 600.0))
    assert not U.lies_true_on_picture(rooms(), dark) and not U.lies_true_on_picture(rooms(), (dark[0] + 255, dark[1])) and not U.lies_true_on_picture([], dark)


def test_a_scan_is_a_picture_under_the_holes_and_is_said_to_be_in_the_pdf_alone():
    from lib import plan_sleeve_dxf as X
    data, copy = U.plan(Scan()), U.pack(rooms())
    grey, size = U.picture(data)
    assert grey.shape == (833, 1389) and size == (1000.0, 600.0) and grey.min() < 70
    d, made = bare({"A2": data, "P-102": copy})
    import fitz
    pg = fitz.open(stream=made["pdf"], filetype="pdf")[0]
    assert SAYS in words(made["pdf"]) and len(pg.get_images()) == 1
    box = pg.get_image_rects(pg.get_images()[0][0])[0]
    x, y = made["moved"][:2]
    k = made["moved"][2]
    assert abs(box.x0 - x) < 0.1 and abs(box.y0 - y) < 0.1 and abs(box.width - 1000 * k) < 0.2 and abs(box.height - 600 * k) < 0.2
    assert "It is a scan, so it is in the PDF alone" in paths(X.dxf(d, None, {"A2": data, "P-102": copy}))[2]

    class Blank(Scan):
        def render(self, clip, dpi):
            return Image.new("L", (1389, 833), 255)
    assert U.plan(Blank()) is None


def test_the_plan_uses_the_room_of_the_sheet_and_its_scale_is_said():
    d, made = bare({"A2": U.pack(rooms())})
    k = made["moved"][2]
    assert k > 1.0 and "SCALE " + H.scale_words(PPI * k) in words(made["pdf"]) and made["conflicts"] == 0
    import fitz
    first = fitz.open(stream=made["pdf"], filetype="pdf")[0]
    x0, y0, x1, y1 = made["plan"]
    s = d["sleeves"][0]
    at = [s["at_pt"][i] * k + made["moved"][i] for i in (0, 1)]
    assert x0 < at[0] < x1 and y0 < at[1] < y1
    near = [r for r in first.get_drawings() if abs((r["rect"].x0 + r["rect"].x1) / 2 - at[0]) < 1 and abs((r["rect"].y0 + r["rect"].y1) / 2 - at[1]) < 1]
    assert near                                                                      # the mark stands where `moved` says it does: a picture of one line is cut by it
    from lib import plan_place_answers as PA
    got = PA.look_at(dict(d, trouble=[{"no": 1, "of": [s["no"]]}]), made, {"no": 1})
    assert got[0] < at[0] < got[2] and got[1] < at[1] < got[3]


def test_a_reading_keeps_the_plan_of_a_floor_without_walls_and_of_no_other(monkeypatch):
    class Page:
        width, height = 1000.0, 600.0

        def __init__(self):
            self.drawings = [{"rect": (min(q[:, 0]), min(q[:, 1]), max(q[:, 0]), max(q[:, 1])), "colour": (0, 0, 0), "items": [("l", tuple(a), tuple(b)) for a, b in zip(q, q[1:])]} for q in rooms(n=200)]

        def close(self):
            pass
    refs = [{"page_id": f"A{f}", "sheet_number": f"A-10{f}", "sheet_title": "PLAN", "file_id": "f", "page_number": 1} for f in "123"]
    for walls, want in ((False, {"A1", "A2", "A3"}), (True, set())):
        inp = {**held(structure=walls)[1], "risers": []}
        monkeypatch.setattr(S, "_read_set", lambda *a, _i=inp: (dict(_i), refs))
        rows = S.read({"tracks": [{"track": "filed", "holes": []}], "pages": refs}, lambda ref: Page())
        assert {r["page_id"] for r in rows if r["record_type"] == S.R_UNDER and r["page_id"].startswith("A")} == want
