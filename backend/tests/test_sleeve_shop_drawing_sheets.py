"""THE SLEEVE SHEETS, from made-up buildings (no customer drawing): every sleeve drawn once with its tag, nothing written over anything else on any of many
random floors, dimensions that measure what they say, DRAFT on every sheet and file, and a floor that says why it has no dimensions or no plan."""
from __future__ import annotations

import io
import math
import random
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_sleeve_shop_drawing_places as M  # noqa: E402
from lib import plan_sleeve_dxf as X  # noqa: E402
from lib import plan_sleeve_place_text as T  # noqa: E402
from lib import plan_sleeve_sheet as H  # noqa: E402
from lib import plan_sleeve_store as S  # noqa: E402
from lib import plan_sleeve_under as U  # noqa: E402
from lib import plan_sleeve_xlsx as W  # noqa: E402
from lib.plan_sleeve_pdf import write  # noqa: E402

RULE = {"add_in": 2.0, "by": "A Person", "at": "2026-12-24T10:00:00", "suggested_by_app": True}
META = {"project": "Made Up House", "date": "December 24, 2026"}
FORBIDDEN = re.compile(r"\bapproved\b|\bfinal\b|for construction", re.I)


def skewed(deg):
    """The grid of the made-up building turned about its corner."""
    a = math.radians(deg)
    g = {k: v for k, v in M.GRID.items()}
    g["lines"] = [dict(ln, **{k: [ln[k][0] * math.cos(a) - ln[k][1] * math.sin(a), ln[k][0] * math.sin(a) + ln[k][1] * math.cos(a)] for k in ("p1_pt", "p2_pt")}) for ln in M.GRID["lines"]]
    return g


def crowded(seed):
    """Groups of pipes as walls hold them: some in a row, some nearly in one another, anywhere on the floor."""
    rng = random.Random(seed)
    rows, k = [], 0
    for _g in range(rng.randint(3, 11)):
        x, y, across = rng.uniform(20, 640), rng.uniform(15, 285), rng.random() < .5
        for _i in range(rng.randint(1, 6)):
            sv, size = rng.choice(["sanitary", "vent", "cold water", "hot water", "storm", "gas"]), rng.choice(["4\"", "3\"", "2\"", "3/4\"", "zz"])
            for f, w in zip("12", ("UP", "UP&DN")):
                rows.append(M.riser(f, f"T-{k}", sv, x, y, f"{size} {w}"))
            k += 1
            x, y = (x + rng.uniform(4, 16), y) if across else (x, y + rng.uniform(4, 16))
    return rows


def floor2(rows=None, **k):
    k.setdefault("rule", RULE)
    return M.build(rows if rows is not None else M.building(), floors="123", **k)["2"]


def words_of(pdf: bytes):
    from pypdf import PdfReader
    return [p.extract_text() for p in PdfReader(io.BytesIO(pdf)).pages]


def flat(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def written(q):
    """The four corners of a dimension's words as they lie on the page, slanted or not."""
    a = math.radians(q["angle"])
    along, up = (math.cos(a), -math.sin(a)), (-math.sin(a), -math.cos(a))
    w, h = H.width(q["text"], H.S_DIM), 0.72 * H.S_DIM
    x, y = q["foot"]
    return [(x + i * w / 2 * along[0] + j * h * up[0], y + i * w / 2 * along[1] + j * h * up[1]) for i, j in ((-1, 0), (1, 0), (1, 1), (-1, 1))]


def over(a, b, by=0.4):
    """Whether two four-cornered shapes lie over one another by more than a hair."""
    for q in (a, b):
        for i in range(4):
            (x0, y0), (x1, y1) = q[i], q[(i + 1) % 4]
            n = math.dist((x0, y0), (x1, y1)) or 1.0
            nx, ny = (y1 - y0) / n, (x0 - x1) / n
            u, v = [x * nx + y * ny for x, y in a], [x * nx + y * ny for x, y in b]
            if min(max(u), max(v)) - max(min(u), min(v)) <= by:
                return False
    return True


@pytest.mark.parametrize("seed", range(30))
def test_no_tag_or_dimension_runs_over_another_or_over_a_sleeve(seed):
    d = floor2(crowded(seed), grids={"S2": skewed([0, 0, 7, -12][seed % 4])})
    s = H.sheets(d, {}, META)
    notes, plan = s["notes"], s["plan"]
    assert not [c for c in s["conflicts"] if c[1] >= T.TEXT] and sum(c[1] for c in s["conflicts"]) < 8 * T.THROUGH      # a line may pass a word on a crowded floor, a word never a word
    tag = {}
    for r, x, foot, w, *_ in notes["tags"]:
        tag[r["no"]] = flat(x, foot - 0.7 * H.S_TAG, x + w + 14 * len(r["trouble"]), foot)
    assert sorted(tag) == [r["no"] for r in d["sleeves"]]                          # each sleeve's tag, once
    for axis in "xy":                                                              # each sleeve's dimension, or the note that says it is in the schedule
        assert {r["no"] for r in d["sleeves"]} - {n for q in notes["dims"] if q["axis"] == axis for n in q["of"]} <= set(notes["left"])
    assert len(notes["left"]) <= 0.2 * len(d["sleeves"])
    boxes = [("tag", n, b) for n, b in tag.items()] + [("dim", i, written(x)) for i, x in enumerate(notes["dims"])]
    boxes += [("sleeve", r["no"], flat(plan.at(r["at_pt"])[0] - 2, plan.at(r["at_pt"])[1] - 2, plan.at(r["at_pt"])[0] + 2, plan.at(r["at_pt"])[1] + 2)) for r in d["sleeves"]]
    for i, a in enumerate(boxes):
        for b in boxes[i + 1:]:
            if not a[0] == b[0] == "sleeve":
                assert not over(a[2], b[2]), (seed, a, b)


def test_a_floor_with_no_room_leaves_dimensions_to_the_schedule_and_says_which():
    rng, rows = random.Random(0), []
    for i in range(64):
        x, y = 60 + 25 * (i % 8) + rng.uniform(-1, 1), 40 + 25 * (i // 8) + rng.uniform(-1, 1)
        rows += [M.riser(f, f"T-{i}", rng.choice(["sanitary", "vent"]), x, y, f'2" {w}') for f, w in zip("12", ("UP", "UP&DN"))]
    d = floor2(rows)
    s = H.sheets(d, {}, META)
    left = s["notes"]["left"]
    assert left and not [c for c in s["conflicts"] if c[1] >= T.TEXT] and len(s["notes"]["tags"]) == len(d["sleeves"]) == 64
    page = " ".join(" ".join(words_of(write(s["pages"]))).split())
    assert "There was no clear room on the plan for every dimension of sleeves " in page and "dimension of sleeves Sleeves" not in page and "in the schedule" in page
    listed = [r for r in W.workbook([d], META)["Plumbing sleeves"].iter_rows(min_row=4, values_only=True) if r[1] in left]
    assert len(listed) == len(left) and all(r[6] and r[7] and r[6] != "no dimension" for r in listed)


@pytest.mark.parametrize("deg", [0, 9, -20])
def test_a_drawn_dimension_is_as_long_as_it_says_and_every_sleeve_has_both(deg):
    d = floor2(grids={"S2": skewed(deg)})
    s = H.sheets(d, {}, META)
    seen = {"x": set(), "y": set()}
    by = {r["no"]: r for r in d["sleeves"]}
    for q in s["notes"]["dims"]:
        for n in q["of"]:
            seen[q["axis"]].add(n)
            want = by[n]["dims"][q["axis"]]["distance_in"]
            assert math.dist(q["a"], q["b"]) / M.PPI == pytest.approx(want, abs=1.05)
            words = H.dim_words(by[n]["dims"][q["axis"]], by[n]["tolerance_in"], None, short=True)
            assert q["text"] in (words, f"No. {', '.join(map(str, q['of']))}:  {words}")        # words nearer to a strange sleeve carry their own number
    assert seen["x"] == seen["y"] == set(by)


def test_every_sheet_says_draft_and_no_file_says_more():
    docs = list(M.build(crowded(3) + [M.ends("2", (120, 130, "sanitary", {}))], rule=RULE).values())
    text = []
    for d in docs:
        pages = words_of(write(H.sheets(d, {}, META)["pages"], "t", H.DRAFT))
        for t in pages:
            assert "DRAFT FOR ENGINEER REVIEW" in t and "Made Up House" in t and "December 24, 2026" in t
        dxf = X.dxf(d, META).decode("ascii")
        assert dxf.count("DRAFT FOR ENGINEER REVIEW") >= 2
        text += pages + [dxf, repr(S.floor_payload(d, {}))]
    wb = W.workbook(docs, META)
    for ws in wb:
        assert "DRAFT FOR ENGINEER REVIEW" in ws["A1"].value and ws.oddFooter.center.text == "DRAFT FOR ENGINEER REVIEW"
        text += [str(c) for r in ws.iter_rows(values_only=True) for c in r if c]
    assert not [t for t in text if FORBIDDEN.search(t)]


def test_without_proven_grid_lines_there_is_no_dimension_anywhere_and_the_sheet_says_why():
    d = floor2(grids={})
    s = H.sheets(d, {}, META)
    assert d["sleeves"] and s["notes"]["dims"] == [] and len(s["notes"]["tags"]) == len(d["sleeves"])
    page = " ".join(words_of(write(s["pages"]))[0].split())
    assert "NO DIMENSIONS ON THIS FLOOR" in page and d["grids"]["why"][:20] in page
    rows = list(W.workbook([d], META)["Plumbing sleeves"].iter_rows(min_row=4, values_only=True))
    assert {r[6] for r in rows} == {r[7] for r in rows} == {"no dimension"} and {r[10] for r in rows} == {None}
    assert "PLUMBING-DIMENSIONS\r\n 10" not in X.dxf(d, META).decode()


def test_a_size_that_is_not_known_is_to_confirm_on_the_sheet_in_the_list_and_in_the_file():
    d = floor2([M.riser("1", "S-1", "sanitary", 100, 100, "UP"), M.riser("2", "S-1", "sanitary", 100, 100, "UP&DN")])
    s, = d["sleeves"]
    assert H.tag_words(s).endswith("size to confirm") and H.hole_words(s) == H.pipe_words(s) == "to confirm"
    assert "size to confirm" in words_of(write(H.sheets(d, {}, META)["pages"]))[0] and "size to confirm" in X.dxf(d, META).decode()


def test_without_a_rule_the_pipe_is_given_and_no_hole():
    d = floor2([M.riser(f, "S-1", "sanitary", 100, 100, f'4" {w}') for f, w in zip("123", ("UP", "UP&DN", "DN"))], rule=None)
    page = " ".join(words_of(write(H.sheets(d, {}, META)["pages"]))[0].split())
    assert "Nobody has picked a rule yet" in page and " hole" not in H.tag_words(d["sleeves"][0]) and H.tag_words(d["sleeves"][0]).endswith("pipe")


def test_what_is_not_placed_and_what_the_engineer_decides_stand_on_the_sheet():
    rows = [M.riser("1", "S-9", "sanitary", 300, 100, '4" UP'), M.riser("2", "S-9", "sanitary", 300, 100, '4" UP&DN'), M.riser("2", "S-10", "sanitary", 302, 101, '4" DN'),
            M.riser("2", "V-77", "vent", 60, 200, '2" UP')]
    d = floor2(rows)
    page = " ".join(" ".join(words_of(write(H.sheets(d, {}, META)["pages"]))).split())
    assert "V-77" in page and "starts on this floor" in page
    assert d["trouble"] and all(" ".join(t["text"].split())[:40] in page for t in d["trouble"])


def test_a_floor_without_a_plan_says_so_and_draws_none():
    d = M.build([M.riser("2", "S-1", "sanitary", 100, 100, '4" UP&DN', placement_refused="registration not confident: anchor fraction 0.089 under 0.100") | {"at_arch": None}], floors="2", structure=[])["2"]
    d = H.in_plain_words(d)
    s = H.sheets(d, {}, META)
    page = " ".join(words_of(write(s["pages"]))[0].split())
    assert not d["sleeves"] and "NO SLEEVE PLAN OF THE 2ND FLOOR CAN BE DRAWN" in page and "anchor" not in page and "registration" not in page
    assert b"No sleeve plan of this floor can be drawn" in X.dxf(d, META)


# ── the drawing file ───────────────────────────────────────────────────────

def entities(data: bytes):
    """The file read back without any CAD package: [{type, layer, code: value}]."""
    lines = data.decode("ascii").split("\r\n")
    assert len(lines) % 2 == 1 and lines[-1] == ""
    pairs = [(int(lines[i]), lines[i + 1]) for i in range(0, len(lines) - 1, 2)]
    start = pairs.index((2, "ENTITIES"))
    out = []
    for c, v in pairs[start + 1:]:
        if c == 0:
            out.append({"type": v})
        else:
            out[-1][c] = v
    assert out[-1]["type"] == "EOF" and out[-2]["type"] == "ENDSEC"
    layers = {pairs[i + 1][1] for i, p in enumerate(pairs[:start]) if p == (0, "LAYER")}
    return out[:-2], layers


def test_the_drawing_file_is_in_inches_with_the_sleeves_where_the_dimensions_say():
    d = floor2([M.riser(f, t, sv, x, y, f'{n}" {w}') for t, sv, x, y, n in (("S-1", "sanitary", 60, 40, 4), ("V-1", "vent", 330, 210, 2), ("CW-1", "cold water", 455, 90, 1), ("S-2", "sanitary", 540, 200, 3))
                for f, w in zip("123", ("UP", "UP&DN", "DN"))])
    ents, layers = entities(X.dxf(d, META))
    assert {e[8] for e in ents if 8 in e} <= layers and {"GRID", "GRID-NAMES", "PLUMBING-TAGS", "PLUMBING-DIMENSIONS", "PLUMBING-SLEEVE-SANITARY"} <= layers
    at = sorted((round(float(e[10]), 1), round(float(e[20]), 1), round(2 * float(e[40]), 2)) for e in ents if e["type"] == "CIRCLE" and e[8].startswith("PLUMBING-SLEEVE-"))
    want = sorted((round(s["at_pt"][0] / M.PPI, 1), round(-s["at_pt"][1] / M.PPI, 1), round(s["hole"]["d_in"], 2)) for s in d["sleeves"] if s["hole"]["d_in"])     # the zero is where 1 and A cross
    assert len(at) == len(want) > 3 and all(math.dist(a, b) < 0.15 for a, b in zip(at, want))
    names = {e[1] for e in ents if e.get(8) == "GRID-NAMES" and e["type"] == "TEXT"}
    assert names == {"1", "2", "3", "A", "B"}
    assert any(e["type"] == "TEXT" and "One unit is one inch. The zero is where grid lines 1 and A cross." in e[1] for e in ents)


# ── the workbook ───────────────────────────────────────────────────────────

def test_the_workbook_has_every_sleeve_with_the_sheets_own_words():
    d = floor2()
    buf = io.BytesIO()
    W.workbook([d], META).save(buf)
    from openpyxl import load_workbook
    ws = load_workbook(io.BytesIO(buf.getvalue()))["Plumbing sleeves"]
    rows = list(ws.iter_rows(min_row=4, values_only=True))
    assert [r[1] for r in rows] == [s["no"] for s in d["sleeves"]]
    for r, s in zip(rows, d["sleeves"]):
        assert r[6] == H.dim_words(s["dims"]["x"], s["tolerance_in"], None) and r[9] == s["hole"]["d_in"] and abs(r[10] - s["dims"]["x"]["distance_in"]) <= 0.25


def test_words_of_a_drawing_never_become_a_formula():
    d = floor2()
    d["sleeves"][0]["tag"] = "=1+1"
    assert W.workbook([d], META)["Plumbing sleeves"]["D4"].value == "'=1+1"


# ── what lies under ────────────────────────────────────────────────────────

def test_the_lines_under_the_sleeves_lose_the_letters_and_keep_the_walls():
    def ln(x0, y0, x1, y1, **k):
        return dict({"items": [("l", (x0, y0), (x1, y1))], "rect": (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)), "layer": "S-WALL"}, **k)
    wall = [ln(0, 0, 200, 0), ln(200, 0, 200, 8), ln(200, 8, 0, 8), ln(0, 8, 0, 0)]
    letter = [ln(50, 50, 50, 59), ln(50, 50, 56, 50), ln(50, 54, 55, 54)]
    runs = U.unpack(U.frame(wall + letter + [ln(0, 90, 300, 90, layer="S-TEXT")]))
    pts = [tuple(p) for p in runs[0].tolist()]
    assert (200.0, 8.0) in pts and not [p for p in pts if 40 < p[1] < 95]


def test_the_grey_background_is_kept_only_when_there_is_one():
    grey, black = (150, 150, 150), (0, 0, 0)
    many = [{"items": [("l", (i, 0), (i, 40))], "rect": (i, 0, i, 40), "colour": grey} for i in range(400)]
    assert U.rooms(many) and U.rooms([dict(m, colour=black) for m in many]) is None and U.rooms(many[:50]) is None


# ── between the reading and the screen ─────────────────────────────────────

def held_of(rows, floors="123"):
    st = [m for f in floors for m in M.columns(f)]
    return S.unpack(S.pack({"plumbing": rows, "structure": st, "scales": {f"A{f}": M.PPI for f in floors}, "titles": {}, "grids": {f"S{f}": M.GRID for f in floors}, "shifts": [], "rules": [],
                            "proofs": {}, "page_sizes": {}}))


def test_what_a_reading_keeps_gives_the_same_floors_again():
    rows = M.building()
    a, b = M.build(rows, rule=RULE), {d["floor"]["key"]: d for d in S.floors(held_of(rows), {"rule": RULE})}
    for k in a:
        assert [(s["tag"], [round(v, 2) for v in s["at_pt"]], s["hole"]["d_in"], s["dims"]["x"]["text"]) for s in a[k]["sleeves"]] == \
               [(s["tag"], [round(v, 2) for v in s["at_pt"]], s["hole"]["d_in"], s["dims"]["x"]["text"]) for s in b[k]["sleeves"]]


def test_the_jobs_own_sleeve_sheet_is_laid_beside_a_finished_sheet_and_changes_no_line_of_it():
    held = held_of(M.building())
    plain = next(d for d in S.floors(held, {"rule": RULE}) if d["floor"]["key"] == "2")
    both = next(d for d in S.floors(held, {"rule": RULE}, M.sleeve_rows(plain, move=9.0)) if d["floor"]["key"] == "2")
    a, b = H.sheets(plain, {}, META), H.sheets(both, {}, META)
    assert both["comparison"] and a["titles"] == b["titles"] and a["notes"]["tags"] and repr(a["notes"]) == repr(b["notes"])
    assert H.beside_page(plain, {}, META) is None and H.beside_page(both, {}, META) is not None      # its own picture, on the screen only


def test_the_job_keeps_the_sleeve_sheet_apart_from_what_the_drawing_is_made_of():
    sleeve_sheet = dict(M.riser("2", "X-1", "sanitary", 10, 10, '4" UP'), plumbing_title="2ND FLOOR SLEEVE PLAN")
    j = S.job_of([("filed", [{"page_id": "A2"}])], M.building(), M.columns("2"), {"sleeves": [{"footprint_arch": {"x": 1, "y": 2}}], "scales": {"A2": 1.5}})
    assert "scales" not in j and len(j["tracks"]) == 1 and "footprint_arch" not in repr(j["tracks"][0]["plumbing"]) + repr(j["tracks"][0]["structure"])
    from lib.plan_sleeve_places import of_a_sleeve_sheet
    if of_a_sleeve_sheet(sleeve_sheet):
        assert "X-1" not in repr(S.job_of([("filed", [])], [sleeve_sheet] + M.building(), [], None)["tracks"][0]["plumbing"])


def test_a_rule_is_kept_with_who_and_when_and_refused_when_it_makes_no_sense():
    a = S.with_rule(None, 2.0, "Pat", "t1")
    b = S.with_rule(a, 1.5, "Sam", "t2")
    assert a["rule"]["suggested_by_app"] and not b["rule"]["suggested_by_app"] and [h["by"] for h in b["history"]] == ["Pat", "Sam"]
    assert S.with_rule(b, None, "Sam", "t3")["rule"] is None
    for bad in (0, -1, 12, 1.1):
        with pytest.raises(ValueError):
            S.with_rule(a, bad, "Pat", "t")


def test_an_answer_draws_the_picked_ends_and_can_be_taken_back():
    rows = [M.riser("2", "S-1", "sanitary", 100, 100, '4" UP&DN'), M.ends("2", (120, 130, "sanitary", {}), (180, 130, "vent", {}))]
    held = held_of(rows)

    def two(p):
        return next(d for d in S.floors(held, p) if d["floor"]["key"] == "2")
    q = next(q for q in two({})["questions"] if q["id"] == "ends:2")
    p = S.with_answer({}, q, "ends:2", [q["choices"][1]["id"], "not one of them"], "Pat", "t1", "2")
    assert [s["service"] for s in two(p)["sleeves"]] == ["vent", "sanitary"] or sorted(s["service"] for s in two(p)["sleeves"]) == ["sanitary", "vent"]
    assert S.floor_payload(two(p), p)["answered"][0]["by"] == "Pat" and S.with_answer({}, q, "ends:2", [c["id"] for c in q["choices"]], "Pat", "t", "2")["answers"][0]["value"] == "all"
    back = S.with_answer(p, None, "ends:2", None, "Pat", "t2")
    assert back["answers"] == [] and len(two(back)["sleeves"]) == 1
    with pytest.raises(ValueError):
        S.with_answer({}, None, "ends:9", "all", "Pat", "t")
    with pytest.raises(ValueError):
        S.with_answer({}, q, "ends:2", "some", "Pat", "t")


def test_the_picture_carries_the_red_band_even_when_only_the_plan_is_shown():
    from PIL import Image
    m = S.drawn(floor2(), {}, META)
    png, w, h = H.picture(m["pdf"], 0, 900, m["plan"])
    im = Image.open(io.BytesIO(png)).convert("RGB")
    assert im.size == (w, h) and w == pytest.approx(900, abs=2)
    r, g, b = im.getpixel((4, 4))
    assert r > 180 and g < 40 and b < 40


def test_several_floors_make_one_file():
    from pypdf import PdfReader
    docs = list(M.build(M.building(), rule=RULE).values())
    one = [S.drawn(d, {}, META) for d in docs]
    assert len(PdfReader(io.BytesIO(S.joined(m["pdf"] for m in one))).pages) == sum(len(m["titles"]) for m in one)
