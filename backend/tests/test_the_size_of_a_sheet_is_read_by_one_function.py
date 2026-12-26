"""An engineer's sheet drawn at another size than the architect's plan: how many of the plan's points one of its points is stands in the line-up as `scale` or as
`ratio` (lib.plan_lineup.scale_of), and every reader puts the sheet at the same feet under both names. A reader that knew one name took the other for "the same size":
it refused ten floors of sleeves, or would have drawn them a quarter off."""
import io
import math
import re
import tokenize
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from lib import plan_align as AL, plan_column_proof as CP, plan_column_questions as CQ, plan_sleeve_ducts as DU, plan_sleeve_outlets as O, plan_sleeve_places as P
from lib import plan_sleeve_under as U, plan_structural as ST
from lib.plan_lineup import scale_of
from tests import test_column_proof as TC, test_sleeve_duct_and_riser_holes as TD, test_sleeve_fixture_outlets as TF, test_sleeve_shop_drawing_places as F

LIB = Path(__file__).resolve().parents[1] / "lib"
K = 4 / 3                       # 1/4" over 3/16"
NAMES = ["scale", "ratio"]
PPI = F.PPI


def lined(name, dx=0.0, dy=0.0, **more):
    return {"usable": True, name: K, "dx": dx, "dy": dy, "rms_in": 0.002, "max_in": 0.01, "anchors": 400, **more}


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("turn", [0, 90, 180, 270])
def test_the_way_there_and_the_way_back(name, turn):
    reg = lined(name, 31.0, -12.0, rotation=turn)
    x, y = AL.to_arch_point(120.0, 45.0, reg)
    if not turn:
        assert (x, y) == pytest.approx((120 * K - 31, 45 * K + 12))
    assert AL.to_sheet_point(x, y, reg) == pytest.approx((120.0, 45.0))


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("turn", [0, 90, 180, 270])
def test_the_lines_under_the_drawing_lie_where_its_points_do(name, turn):
    runs = [[(10.0, 10.0), (200.0, 10.0), (200.0, 150.0)]]
    reg = lined(name, 31.0, -12.0, rotation=turn)
    got, = U.placed(U.pack(runs), reg)
    assert got == pytest.approx(np.array([AL.to_arch_point(x, y, reg) for x, y in runs[0]]), abs=0.1)


@pytest.mark.parametrize("name", NAMES)
def test_the_scale_of_a_plan_from_the_sheet_laid_on_it(name):
    got = {}
    P._by_lineup(got, [1.125], [("A2", lined(name))], {})
    assert got == {"A2": pytest.approx(1.5)}


def small(rows, name):
    """The same rows from plumbing sheets drawn at three quarters of the plan's size."""
    out = []
    for r in rows:
        r = dict(r, registration=lined(name))
        for k in ("stack_at", "tag_at"):
            if r.get(k):
                r[k] = tuple(v / K for v in r[k])
        out.append(r)
    return out


@pytest.mark.parametrize("name", NAMES)
def test_the_pipes_and_the_line_up_the_drawing_is_made_with(name):
    rows = [F.riser(f, "S-1", "sanitary", 100, 100, '4" UP&DN') for f in "123"]
    same, got = F.build(rows)["2"], F.build(small(rows, name))["2"]
    assert [s["at_pt"] for s in got["sleeves"]] == [s["at_pt"] for s in same["sleeves"]] and got["sleeves"]
    assert [s["lineup"]["scale"] for s in got["sheets_used"] if s["role"] == "plumbing"] == [pytest.approx(K)]


@pytest.mark.parametrize("name", NAMES)
def test_the_fixtures_of_a_smaller_sheet(name):
    big, less = TF.Plan().room(100, 60), TF.Plan(PPI / K).room(100, 60)
    want = big.bathroom()
    less.bathroom()
    rows = small(TF.pipes(), name)
    got = F.build(rows, fixtures=TF.held({"P-102": less}), rule=TF.RULE)["2"]
    same = F.build(TF.pipes(), fixtures=TF.held({"P-102": big}), rule=TF.RULE)["2"]
    assert len(same["outlets"]) == len(want) == 2
    TF.one_to_one([(o["kind"], o["at_pt"]) for o in same["outlets"]], got["outlets"])
    S = P._Set(rows, [m for f in "123" for m in F.columns(f)], {f"A{f}": PPI for f in "123"}, {})
    assert ("P-102", pytest.approx(PPI / K), True) in O.wanted(S, {f"A{f}": PPI for f in "123"})


@pytest.mark.parametrize("name", NAMES)
def test_the_ducts_of_a_smaller_sheet(name):
    sh = TD.sheet("2", [TD.mark(300, 60, "12X8 DN", 12, 8)])
    for m in sh["marks"]:
        m.update(at=[v / K for v in m["at"]], w=m["w"] / K, h=m["h"] / K)
    sh["regs"]["A2"] = lined(name)
    r, = TD.floors([sh])["2"]["ducts"]
    assert r["at_pt"] == pytest.approx([300 * PPI, 60 * PPI], abs=0.02) and not r["doubt"]


@pytest.mark.parametrize("name", NAMES)
def test_the_part_of_a_smaller_sheet_that_lies_on_the_plan(name):
    pts = np.array([(40.0 + 37 * i, 60.0 + 29 * j) for i in range(8) for j in range(8)])
    got = DU._area({"corners": pts}, {"corners": (pts + (31.0, -12.0)) / K}, lined(name, 31.0, -12.0))
    assert got == pytest.approx([(40 + 31) / K, (60 - 12) / K, (40 + 37 * 7 + 31) / K, (60 + 29 * 7 - 12) / K], abs=8)


class Page:
    """A page that prints its scale and nothing else."""
    width, height, rotation = 2592.0, 1728.0, 0

    def __init__(self, scale):
        self.drawings, self.lines = [], []
        self.directed_word_boxes = [(t, 100.0 + 40 * i, 100.0, 130.0 + 40 * i, 110.0, "ltr") for i, t in enumerate(f"SCALE: {scale} = 1'-0\"".split())]
        self.words = [(w[0], w[1], w[2]) for w in self.directed_word_boxes]
        self.directed_words = [(*w, "ltr") for w in self.words]

    def close(self):
        pass


@pytest.mark.parametrize("name", NAMES)
def test_a_plan_keeps_its_scale_when_a_smaller_sheet_lies_on_it_at_its_own(name):
    """1/4" on the plan and 3/16" on the engineer's sheets say the same feet: nothing is unsure, and no floor is refused."""
    st = [dict(m, registration=lined(name)) for f in "12" for m in F.columns(f)]
    pl = small([F.riser(f, "S-1", "sanitary", 100, 100, '4" UP&DN') for f in "12"], name)
    pages = [F.arch(f) for f in "12"] + [{"page_id": f"S{f}", "sheet_number": f"S-10{f}", "sheet_title": "FRAMING PLAN", "file_name": "s.pdf", "page_number": 1} for f in "12"] + [
        {"page_id": f"P-10{f}", "sheet_number": f"P-10{f}", "sheet_title": f"{F.ORD[f]} FLOOR PLUMBING PLAN", "file_name": "p.pdf", "page_number": 1} for f in "12"]
    read = P.read_sheets(plumbing=pl, structure=st, scales={}, pages=pages, open_page=lambda p: Page('1/4"' if str(p["page_id"]).startswith("A") else '3/16"'))
    assert read["scales"] == {"A1": pytest.approx(1.5), "A2": pytest.approx(1.5)} and not read["scale_notes"]


@pytest.mark.parametrize("name", NAMES)
def test_an_outline_nobody_could_read_is_asked_at_its_own_place(name):
    """The column's proof and the question's two pictures: the stored pair keeps the size, and the outline lies on the plan where it is drawn."""
    reg = lined(name, 31.0, -12.0)
    result = {"summary": {}, "rows": [], "pairs": [{"s": "S-102", "a": "A-102", "level": "FLOOR_2", "s_sheet": {"page_id": "s"}, "a_sheet": {"page_id": "a"}, "elements": 0, "unassigned_tags": [], "registration": reg}]}
    result["summary"]["pairs"] = result["pairs"]
    kept = ST.track_row("filed", result, project_id="p", company_id="c")["pairs"][0]["registration"]
    assert scale_of(kept) == pytest.approx(K)
    e = TC.skip(300.0, 200.0)
    on_sheet = dict(e, at=list(AL.to_sheet_point(300.0, 200.0, reg)), box=CP.laid_box(e["box"], reg, AL.to_sheet_point))
    row = TC.track_of((TC.PAGE, [on_sheet], 31.0, -12.0, "S-102"))
    row["pairs"][0]["registration"] = kept
    pages = CP.structure_by_page([row])
    got, = [x for pg in pages.values() for x in pg.get("skipped") or []]
    assert got["at"] == pytest.approx((300.0, 200.0), abs=0.01) and got["box_a"] == pytest.approx(e["box"], abs=0.01)
    seen = []

    class Sheet:
        width = height = 2000.0

        def __init__(self, n):
            self.n = n

        def render(self, clip, dpi):
            from PIL import Image
            seen.append((self.n, clip))
            return Image.new("RGB", (max(1, int((clip[2] - clip[0]) * dpi / 72)), max(1, int((clip[3] - clip[1]) * dpi / 72))))
    CQ._crop_row(Sheet("s"), Sheet("a"), got, 200)
    mid = {n: ((c[0] + c[2]) / 2, (c[1] + c[3]) / 2) for n, c in seen}
    assert mid["a"] == pytest.approx((300.0, 200.0), abs=1) and mid["s"] == pytest.approx(on_sheet["at"], abs=1)


# ── by one function ─────────────────────────────────────────────────────────

FILES = sorted({p for pat in ("plan_sleeve*.py", "plan_clash*.py", "plan_model3d*.py", "plan_column_*.py") for p in LIB.glob(pat)})
READS = re.compile(r"""(\w+(?:\[[^\]]*\]|\([^()]*\))*)\s*(?:\.get\(\s*|\[)(["'])(scale|ratio)\2\s*[\]),]""")
#: what is no line-up: a part of a stored 3D body, the 3D's own scale, a column's drawn over its scheduled size
OTHER = {("plan_model3d.py", "node"), ("plan_model3d.py", "m"), ("plan_model3d.py", "res"), ("plan_columns_by_mark.py", "w")}


def code_of(path):
    """The code without its remarks (the text of a string stays: it holds the names)."""
    src = path.read_text(encoding="utf-8")
    lines = src.splitlines(keepends=True)
    for t in tokenize.generate_tokens(io.StringIO(src).readline):
        if t.type == tokenize.COMMENT:
            i = t.start[0] - 1
            lines[i] = lines[i][:t.start[1]] + "\n"
    return "".join(lines)


def test_no_reader_takes_the_size_of_a_line_up_by_one_of_its_names():
    assert len(FILES) > 40
    found = [(p.name, m.group(0)) for p in FILES for m in READS.finditer(code_of(p)) if (p.name, m.group(1)) not in OTHER]
    assert not found, found
