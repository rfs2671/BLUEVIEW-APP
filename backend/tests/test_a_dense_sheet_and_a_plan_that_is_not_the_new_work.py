"""THE DUCTS AND SPRINKLER PIPES OF THE 3D, on made-up plans (no customer drawing): a sheet that is too dense costs the sleeve drawing nothing and every other sheet nothing;
a wrong name for the air is worse than none; a plan that is not the new work is not drawn as if it were; and nothing is left out without a word."""
from __future__ import annotations

import asyncio
import random
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_each_plan_of_a_sheet_lies_on_its_own_floor as E  # noqa: E402
from test_each_plan_of_a_sheet_lies_on_its_own_floor import ONE, REFS, TWO, UNDER, Page, Picture, arch, ends, hvac, read, ref  # noqa: E402
from lib import plan_duct_marks as D, plan_page, plan_picture_lines as PL, plan_run_lines as RL, plan_set_health as H, plan_sleeve_ducts as DU, plan_sleeve_store as SV  # noqa: E402

K = 12.0 / 18.0
ARCH = {"A-101": lambda: arch("1"), "A-102": lambda: arch("2")}


def one_plan(title, floor="1", y=0):
    p = Page()
    p.walls(floor, *ONE)
    p.run(320, 190 + y)
    p.titled(title, ONE[0], ONE[1] + UNDER)
    return p


# ── a dense sheet ───────────────────────────────────────────────────────────

class Job:
    """A made-up job read by the real `make`: its pages are the made-up plans, its sleeve rows a stand-in."""

    def __init__(self, monkeypatch, tmp_path, pages, refs, page_of=None):
        self.pages, self.refs, self.folder = pages, refs, str(tmp_path)
        self.pdf = tmp_path / "made-up.pdf"
        self.pdf.write_bytes(b"x")
        n = {r["page_id"]: i + 1 for i, r in enumerate(refs)}
        self.refs = [dict(r, page_number=n[r["page_id"]], file_id="f") for r in refs]
        by = {n[k]: p for k, p in pages.items()}
        page_of = page_of or {"1": "A-101", "2": "A-102"}
        from lib import plan_sleeve_added as AD, plan_sleeve_places as P
        monkeypatch.setattr(P, "read_sheets", lambda **_k: {"shifts": {}, "scales": {p: E.PPI for p in page_of.values()}, "unnamed": ["one"], "titles": {}})
        monkeypatch.setattr(DU, "_set_of", lambda _h: SimpleNamespace(page_of=dict(page_of), pages={r["page_id"]: r for r in self.refs}))
        monkeypatch.setattr(SV, "floors", lambda _h: [])
        monkeypatch.setattr(AD, "read_rooms", lambda *_a: [])
        monkeypatch.setattr(plan_page, "PlanPage", lambda _path, number, cache_dir=None: by[number])
        monkeypatch.setattr(H, "_memory_headroom_bytes", lambda *a: 64 << 30)
        monkeypatch.setattr(H, "_stop_pool", lambda pool, _fine=False: pool.shutdown(wait=False))
        for p in pages.values():
            p.path = str(self.pdf)

    def make(self):
        job = {"tracks": [{"track": "filed", "page_ids": [r["page_id"] for r in self.refs], "plumbing": [], "structure": [], "titles": {}, "floor_names": {}, "holes": []}], "pages": self.refs}
        look = lambda _p: SimpleNamespace(path=str(self.pdf), close=lambda: None)                                    # noqa: E731
        return asyncio.run(SV.make(job, look, self.folder, look=look, make_pool=ThreadPoolExecutor))


def two_sheets():
    return {"A-101": arch("1"), "A-102": arch("2"), "M-101": one_plan("1ST FLOOR HVAC PLAN"), "M-102": one_plan("2ND FLOOR HVAC PLAN", "2")}


TWO_REFS = REFS[:2] + [ref("M-101", "FIRST FLOOR HVAC PLAN", "ME"), ref("M-102", "SECOND FLOOR HVAC PLAN", "ME")]


def test_lines_that_take_for_ever_do_not_cost_the_sleeve_drawing(monkeypatch, tmp_path):
    from lib import plan_clash_run as R
    real, slow, go_on = RL.of_sheet, [], threading.Event()

    def of_sheet(*a):
        slow.append(1)
        if len(slow) == 1:
            go_on.wait(40.0)                               # a step that looks at no clock
        return real(*a)
    monkeypatch.setattr(RL, "of_sheet", of_sheet)
    monkeypatch.setattr(R, "LOOK_S", 0.05)
    monkeypatch.setattr(SV, "CEILING_S", 15.0)
    monkeypatch.setattr(SV, "SHEET_S", 3.0, raising=False)
    monkeypatch.setattr(SV, "GRACE_S", 1.0, raising=False)
    try:
        out = Job(monkeypatch, tmp_path, two_sheets(), TWO_REFS).make()
    finally:
        go_on.set()
    assert [d["record_type"] for d in out["docs"]] == [SV.R_INPUT]
    rows = {r["sheet"]: r for r in out["lines"]}           # the sheet it hung at says so, and the one after it is read
    assert not rows["M-101"]["lines"] and rows["M-101"]["why_none"] == "this sheet is too dense to read" and rows["M-101"]["not_read"]
    assert len(rows["M-102"]["lines"]) == 1 and not out.get("lines_failed")


def test_a_reader_that_dies_at_a_sheet_loses_that_sheet_alone(monkeypatch, tmp_path):
    from concurrent.futures.process import BrokenProcessPool
    from lib import plan_clash_run as R, plan_run_plans as RP
    real = getattr(RP, "of_sheet", None)
    monkeypatch.setattr(R, "LOOK_S", 0.05)

    class Died(BaseException):
        pass

    def of_sheet(row, plans):
        if row["sheet"] == "M-101":
            raise Died
        return real(row, plans)

    class Pool(ThreadPoolExecutor):
        def submit(self, f, *a, **k):
            def run():
                try:
                    return f(*a, **k)
                except Died:
                    raise BrokenProcessPool("out of memory")
            return super().submit(run)
    monkeypatch.setattr(RP, "of_sheet", of_sheet)
    job = Job(monkeypatch, tmp_path, two_sheets(), TWO_REFS)
    monkeypatch.setitem(globals(), "ThreadPoolExecutor", Pool)
    out = job.make()
    rows = {r["sheet"]: r for r in out["lines"]}
    assert out["docs"] and rows["M-101"]["not_read"] and "could not be read" in rows["M-101"]["why_none"] and len(rows["M-102"]["lines"]) == 1


def test_when_the_lines_cannot_be_read_at_all_the_drawing_is_there_and_it_is_said(monkeypatch, tmp_path):
    def broken(*_a, **_k):
        raise MemoryError
    monkeypatch.setattr(SV, "sideways", broken)
    out = Job(monkeypatch, tmp_path, two_sheets(), TWO_REFS).make()
    assert out["docs"] and out["lines_failed"] and {r["sheet"] for r in out["lines"]} == {"M-101", "M-102"} and all(r["not_read"] for r in out["lines"])


def dense(n):
    r, p = random.Random(1), Page(3000.0, 2000.0)
    for _ in range(n):
        x, y, long = r.uniform(0, 2900), r.uniform(0, 1900), r.uniform(8, 60)
        p.pen((x, y), (x + long, y) if r.random() < 0.5 else (x, y + long))
    for _ in range(200):
        p.word("8X6", r.uniform(0, 2900), r.uniform(0, 1900))
        p.register(r.uniform(0, 2900), r.uniform(0, 1900))
    return p


def test_the_time_of_a_sheet_ends_its_reading_wherever_it_is():
    from lib.plan_run_clock import TooLong, within
    p = dense(9000)
    marks = D.read(p, True)["marks"]
    t = time.monotonic()
    with pytest.raises(TooLong):
        with within(1.0):
            RL.of_sheet(p, None, True, marks, K)
    assert time.monotonic() - t < 2.0


def test_the_sheets_after_the_time_is_used_up_say_so(monkeypatch):
    pages = two_sheets()
    held = {"plumbing": [], "structure": [], "scales": {"A-101": E.PPI, "A-102": E.PPI}}
    monkeypatch.setattr(DU, "_set_of", lambda _h: SimpleNamespace(page_of={"1": "A-101", "2": "A-102"}, pages={r["page_id"]: r for r in TWO_REFS}))
    held["trades"] = DU.read_sheets(held, TWO_REFS, lambda r: pages[r["page_id"]])
    rows = SV.sideways([{"track": "filed", "held": held, "pages": TWO_REFS}], lambda r: pages[r["page_id"]], 0.0)
    assert [(r["sheet"], r["not_read"]) for r in rows] == [("M-101", True), ("M-102", True)] and all("time" in r["why_none"] for r in rows)


def test_two_thousand_ducts_are_held_against_each_other_with_one_grid(monkeypatch):
    r, lines = random.Random(3), []
    for i in range(300):
        x, y = r.uniform(0, 1500), r.uniform(0, 900)
        pts = [(x, y), (x + r.uniform(20, 200), y)]
        pts.append((pts[1][0], y + r.uniform(20, 90)))
        lines.append({"pts": pts})
        if i % 3 == 0:                                     # and a shorter one that begins along it
            lines.append({"pts": [(x + 2, y + 0.3), (pts[1][0], y + 0.3), (pts[1][0] + 40, y - 60)]})
    made, real = [], RL._Grid

    class Grid(real):
        def __init__(self, *a, **k):
            made.append(1)
            super().__init__(*a, **k)

    def slowly(lines, reach=1.0):
        out = [dict(q) for q in lines]
        for i in sorted(range(len(out)), key=lambda i: sum(RL.math.dist(a, b) for a, b in zip(out[i]["pts"], out[i]["pts"][1:]))):
            rest, pts = real([(tuple(a), tuple(b)) for j, q in enumerate(out) if j != i for a, b in zip(q["pts"], q["pts"][1:])]), out[i]["pts"]
            while len(pts) > 1 and RL._lies_on(pts[-2:], rest, reach):
                pts = pts[:-1]
            while len(pts) > 1 and RL._lies_on(pts[:2], rest, reach):
                pts = pts[1:]
            out[i]["pts"] = pts
        return [q for q in out if len(q["pts"]) > 1]
    want = slowly(lines)
    monkeypatch.setattr(RL, "_Grid", Grid)
    assert RL._apart(lines) == want and len(want) < len(lines) + 1 and any(len(a["pts"]) < 3 for a in want)
    assert len(made) == 1


def test_a_picture_on_a_very_large_sheet_is_not_held_whole(monkeypatch):
    class Big:
        width, height = 14400.0, 14400.0

        def render(self, clip, dpi):
            raise AssertionError("200 x 200 inches were begun")
    with pytest.raises(ValueError, match="too large"):
        PL.with_lines({}, Big())
    # a large one that can still be read is traced with fewer picture elements, and its walls stand where they are
    seen, page = [], Picture(arch("1"))
    real = page.render
    page.render = lambda clip, dpi: seen.append(dpi) or real(clip, dpi)
    fine = PL.with_lines({}, page)
    monkeypatch.setattr(PL, "MOST_PX", int(1200 * 900 * 4), raising=False)
    coarse = PL.with_lines({}, page)
    assert max(seen) == 216 and min(seen) == 144
    near = [min(abs(a[0] - b[0]) + abs(a[1] - b[1]) + abs(a[2] - b[2]) + abs(a[3] - b[3]) for b in fine["segs"]) for a in coarse["segs"]]
    assert len(near) > 20 and sorted(near)[int(0.9 * len(near))] <= 2.5


# ── the air a duct carries ──────────────────────────────────────────────────

def unit_and_register(tag="CD-1"):
    """An air unit with a bathroom fan's tag written inside its outline, over the fan's own small box; its supply duct runs to a register."""
    p = Page()
    p.box(300, 300, 60, 60)
    p.word("EF-1", 300, 290)
    p.box(300, 310, 14, 14, cross=2)
    p.register(600, 300)
    if tag:
        p.word(tag, 600, 286)
    p.pen((330, 300), (596.5, 300))
    p.word("24X6", 460, 294)
    return p


@pytest.mark.parametrize("tag, legend, air", [("CD-1", {"EF": "exhaust air"}, None), ("CD-1", {"EF": "exhaust air", "CD": "supply air"}, "supply air"), (None, {"EF": "exhaust air"}, None)])
def test_a_fan_written_in_the_box_of_an_air_unit_does_not_name_the_ducts_of_the_unit(tag, legend, air):
    p = unit_and_register(tag)
    q, = RL.with_legend(RL.of_sheet(p, None, True, D.read(p, True)["marks"], K), legend)["lines"]
    assert q["system"] == air


def test_the_duct_of_the_small_fan_in_the_box_is_the_fans():
    p = unit_and_register(None)
    p.pen((300, 317), (300, 420))
    p.register(300, 423.5)
    p.word("6X6", 312, 380)
    got = {q["size"]: q["system"] for q in RL.with_legend(RL.of_sheet(p, None, True, D.read(p, True)["marks"], K), {"EF": "exhaust air"})["lines"]}
    assert got == {"24x6": None, "6x6": "exhaust air"}


def test_a_duct_that_ends_or_passes_in_the_box_of_a_unit_is_not_the_units():
    """The fan's duct ends at the fan, not at the unit it is drawn in; and one that only has a joint there goes on."""
    corners = lambda x, y, r: tuple((x + a * r, y + b * r) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1)))         # noqa: E731
    unit, fan, untagged = ((x, y, r, corners(x, y, r)) for x, y, r in ((100.0, 100.0, 40.0), (110.0, 100.0, 9.0), (75.0, 100.0, 9.0)))
    named = [(unit, "AC"), (fan, "EF")]
    at = lambda p, joint=False: RL._named_at(named, [fan, untagged], p, joint)                                    # noqa: E731
    assert at((119.0, 100.0)) == {"EF"} and at((66.0, 100.0)) == set()
    assert at((141.0, 100.0)) == {"AC"} and at((100.0, 130.0), joint=True) == set()


def test_a_tag_nobody_explains_at_the_other_end_leaves_the_duct_unnamed():
    q = {"pts": [(0, 0), (9, 0)], "size": "8x6", "width_pt": None}
    air = lambda **k: RL.with_legend({"lines": [dict(q, **k)], "orders": [], "unread": [], "why": None}, {"EF": "exhaust air"})["lines"][0]["system"]      # noqa: E731
    assert air(letters=["EF"], said=[], clear=[]) == "exhaust air"
    assert air(letters=["CD", "EF"], said=[], clear=[]) is None
    assert air(letters=["KX"], said=["exhaust air"], clear=["KX"]) == "exhaust air"      # its own note says what it is
    assert air(letters=["KX", "CD"], said=["exhaust air"], clear=["KX"]) is None


# ── plans that are not the new work ─────────────────────────────────────────

NOT_NEW = ["1ST FLOOR ALTERNATE HVAC PLAN", "EXISTING 1ST FLOOR HVAC PLAN", "1ST FLOOR HVAC DEMOLITION PLAN", "1ST FLOOR HVAC REMOVALS PLAN"]
WORDS = ["an alternate plan", "the plan of the existing building", "a demolition plan", "a demolition plan"]


@pytest.mark.parametrize("title, words", zip(NOT_NEW, WORDS))
@pytest.mark.parametrize("sheet", ["FIRST FLOOR HVAC PLANS", "HVAC PLANS"])
def test_of_two_plans_of_a_floor_on_one_sheet_the_new_work_is_drawn(monkeypatch, title, words, sheet):
    m = hvac(("1ST FLOOR HVAC PLAN", title), ("1", "1"))
    _s, rows = read({"A-101": arch("1"), "M-101": m}, [REFS[0], ref("M-101", sheet, "ME")], page_of={"1": "A-101"}, monkeypatch=monkeypatch)
    new, other = sorted(rows, key=lambda r: r["plan_title"] == title)
    assert ends(new) == [[(324, 190), (636, 190)]] and new["plan_title"] == "1ST FLOOR HVAC PLAN"
    assert other["plan_title"] == title and not other["lines"] and words in other["why_none"]


@pytest.mark.parametrize("title, words", zip(NOT_NEW, WORDS))
def test_such_a_plan_on_a_sheet_of_its_own(monkeypatch, title, words):
    refs = [REFS[0], ref("M-101", title, "ME"), ref("M-102", "FIRST FLOOR HVAC PLAN", "ME")]
    # beside the plan of the new work
    _s, rows = read({"A-101": arch("1"), "M-101": one_plan(title), "M-102": one_plan("1ST FLOOR HVAC PLAN", y=40)}, refs, page_of={"1": "A-101"}, monkeypatch=monkeypatch)
    other, new = rows
    assert not other["lines"] and words in other["why_none"] and new["lines"]
    # and alone: never without a word, and what is taken out never
    _s, (row,) = read({"A-101": arch("1"), "M-101": one_plan(title)}, refs[:2], page_of={"1": "A-101"}, monkeypatch=monkeypatch)
    if "demolition" in words:
        assert not row["lines"] and "taken out" in row["why_none"]
    else:
        assert row["lines"] and words in row["work_said"]


def test_two_alternates_and_no_plan_of_the_new_work_are_neither_of_them_drawn(monkeypatch):
    refs = [REFS[0]] + [ref(f"M-10{i}", f"FIRST FLOOR HVAC PLAN - OPTION {c}", "ME") for i, c in ((1, "A"), (2, "B"))]
    _s, rows = read({"A-101": arch("1"), "M-101": one_plan("1ST FLOOR HVAC PLAN - OPTION A"), "M-102": one_plan("1ST FLOOR HVAC PLAN - OPTION B", y=40)}, refs, page_of={"1": "A-101"}, monkeypatch=monkeypatch)
    assert len(rows) == 2 and all(not r["lines"] and "2 plans show this floor (M-10" in r["why_none"] and "cannot tell which one counts" in r["why_none"] for r in rows)


def sheet_rows(lines, floors, here=lambda _p: True, title="HVAC", **more):
    run = {"lines": lines, "heads": [], "unread": [], "orders": [], "why": None, "failed": False}
    sh = {"page_id": "m", "sheet": "M-5", "title": title, "trade": "mechanical", "floors": floors, "why_not": None, "file_name": "m.pdf",
          "regs": {"a5": {"usable": True, "rms_in": 0.2, "scale": 1.0, "dx": 0.0, "dy": 0.0}}}
    return RL.rows("filed", [sh] + more.get("sheets", []), dict({"m": run}, **more.get("runs", {})), {f: "a5" for f in floors}, {"a5": 1.5}, lambda _s, _a: here)


def duct(*pts, floors=None):
    return {"pts": [tuple(map(float, p)) for p in pts], "size": "6x6", "width_pt": None, "letters": [], "said": [], "floors": floors}


def test_an_alternate_typical_plan_is_drawn_on_the_floors_that_have_no_other():
    lines = [duct((0, 0), (0, 50))]
    more = {"page_id": "n", "sheet": "M-6", "title": "4TH FLOOR HVAC PLAN", "trade": "mechanical", "floors": ["4"], "why_not": None, "file_name": "m.pdf", "regs": {"a5": {"usable": True, "rms_in": 0.2, "scale": 1.0, "dx": 0.0, "dy": 0.0}}}
    run = {"lines": [duct((90, 0), (90, 50))], "heads": [], "unread": [], "orders": [], "why": None, "failed": False}
    rows = sheet_rows(lines, ["3", "4"], title="ALTERNATE 3RD & 4TH FLOOR HVAC PLAN", sheets=[more], runs={"n": run})
    got = sorted((r["sheet"], r["levels"], len(r["lines"])) for r in rows)
    assert got == [("M-5", ["FLOOR_3"], 1), ("M-5", ["FLOOR_4"], 0), ("M-6", ["FLOOR_4"], 1)]


# ── titles: a word nobody knows leads to a sentence, never to a second plan over the first, and never to a reason that is not true ──

DEMO = "it is a demolition plan"


def titled(*titles, trade="mechanical", floors=("1",), on_one_sheet=None):
    """The rows of one plan for each title, every one with a duct of its own; `on_one_sheet`: the title of the sheet they all are on."""
    reg = {"a1": {"usable": True, "rms_in": 0.2, "scale": 1.0, "dx": 0.0, "dy": 0.0}}
    run = lambda i: {"lines": [duct((90 * i, 0), (90 * i, 50))], "heads": [], "unread": [], "orders": [], "why": None, "failed": False}                       # noqa: E731
    sheet = lambda i, t: {"page_id": f"m{i}", "sheet": f"M-{i}", "title": t, "trade": trade, "floors": list(floors), "why_not": None, "file_name": "m.pdf", "regs": reg}       # noqa: E731
    if on_one_sheet is None:
        sheets, runs = [sheet(i, t) for i, t in enumerate(titles, 1)], {f"m{i}": run(i) for i in range(1, len(titles) + 1)}
    else:
        sheets = [sheet(1, on_one_sheet)]
        runs = {"m1": {"plans": [{"title": t, "floors": list(floors), "box": (0, 0, 9, 9), "regs": reg, "page_of": {f: "a1" for f in floors}, "scales": {"a1": 1.5}, "view": {}, "arch_titles": {}, "why_not": None,
                                  "run": run(i), "failed": False} for i, t in enumerate(titles, 1)]}}
    return RL.rows("filed", sheets, runs, {f: "a1" for f in floors}, {"a1": 1.5}, lambda _s, _a: lambda _p: True)


@pytest.mark.parametrize("title", ["FIRST FLOOR SMOKE REMOVAL PLAN", "1ST FLOOR SMOKE & HEAT REMOVAL PLAN", "1ST FLOOR ALTERATION HVAC PLAN", "MECHANICAL PLAN OF THE 1ST FLOOR (NEW WORK)"])
def test_new_work_is_drawn_without_a_word(title):
    row, = titled(title)
    assert row["lines"] and not row.get("work_said") and not row["why_none"]


@pytest.mark.parametrize("title", ["FIRST FLOOR HVAC DEMOLITION AND NEW WORK PLAN", "1ST FLOOR HVAC DEMO & CONSTRUCTION PLAN", "1ST FLOOR HVAC PLAN (EXISTING DUCT TO BE REMOVED SHOWN DASHED)", "PROPOSED 1ST FLOOR HVAC PLAN AND REMOVALS"])
def test_a_plan_of_new_work_and_of_what_is_taken_out_is_drawn_and_says_so(title):
    row, = titled(title)
    assert row["lines"] and "taken out" in row["work_said"] and "M-1" in row["work_said"]


@pytest.mark.parametrize("title", ["1ST FLOOR HVAC DEMOLITION PLAN", "1ST FLOOR HVAC REMOVALS PLAN", "DEMO PLAN - 1ST FLOOR", "1ST FLOOR AIR CONDITIONING REMOVALS PLAN", "1ST FLOOR HVAC DEMOLITION PLAN (SEE M-102 FOR NEW WORK)",
                                   "EXISTING & DEMOLITION PLAN 1ST FLOOR", "1ST FLOOR HVAC DEMOLITION PLAN - NOT FOR CONSTRUCTION"])
def test_a_plan_of_demolition_alone_is_never_drawn(title):
    row, = titled(title)
    assert not row["lines"] and DEMO in row["why_none"]


@pytest.mark.parametrize("title", ["1ST FLOOR REMOVAL AND REPLACEMENT PLAN", "1ST FLOOR SMOKE EXHAUST REMOVAL PLAN", "1ST FLOOR HVAC DEMOLITION PLAN - PHASE 2"])
def test_a_title_of_demolition_that_may_be_of_new_work_is_not_drawn_and_claims_nothing(title):
    row, = titled(title)
    assert not row["lines"] and DEMO not in row["why_none"] and "cannot tell" in row["why_none"]


def test_a_plans_own_title_decides_on_a_sheet_of_demolition_and_new_work():
    rows = titled("1ST FLOOR HVAC PLAN", on_one_sheet="FIRST FLOOR DEMOLITION AND NEW HVAC PLANS")
    assert rows[0]["lines"] and "taken out" in rows[0]["work_said"]
    new, demo = titled("1ST FLOOR HVAC PLAN", "1ST FLOOR DEMOLITION PLAN", on_one_sheet="FIRST FLOOR DEMOLITION AND NEW HVAC PLANS")
    assert new["lines"] and not new.get("work_said") and not demo["lines"] and DEMO in demo["why_none"]


OTHER = ["FIRST FLOOR ALT HVAC PLAN", "FIRST FLOOR HVAC PLAN - ALT. 1", "FIRST FLOOR HVAC PLAN - SUPERSEDED", "FIRST FLOOR HVAC PLAN - NOT IN CONTRACT", "FIRST FLOOR HVAC PLAN - BASE BID", "1ST FLOOR HVAC PLAN REV. 2",
         "1ST FLOOR HVAC PLAN - VOID", "1ST FLOOR HVAC PLAN - PHASE 2", "1ST FLOOR HVAC PLAN - AFTER DEMOLITION", "1ST FLOOR HVAC PLAN: ZQXV"]


@pytest.mark.parametrize("title", OTHER)
@pytest.mark.parametrize("sheet", [None, "FIRST FLOOR HVAC PLANS"])
def test_the_plan_whose_title_says_something_else_gives_way_and_the_reason_quotes_it(title, sheet):
    for pair in ((title, "FIRST FLOOR HVAC PLAN"), ("FIRST FLOOR HVAC PLAN", title)):
        rows = titled(*pair, on_one_sheet=sheet)
        plain, other = sorted(rows, key=lambda r: title in (r.get("plan_title"), r["sheet_title"]))
        assert plain["lines"] and not plain.get("work_said") and not other["lines"]
        assert "also says" in other["why_none"] and "is the plan of this floor" in other["why_none"] and "alternate" not in other["why_none"] and DEMO not in other["why_none"]


@pytest.mark.parametrize("pair", [("1ST FLOOR HVAC PLAN", "FIRST FLOOR MECHANICAL PLAN"), ("1ST FLOOR HVAC PLAN - BID SET", "1ST FLOOR HVAC PLAN - SUPERSEDED"), ("1ST FLOOR HVAC PLAN", "1ST FLOOR HVAC PLAN AND DETAILS"),
                                  ("1ST FLOOR HVAC PLAN - EAST", "1ST FLOOR MECHANICAL PLAN - EAST"), ("EXISTING 1ST FLOOR HVAC PLAN", "1ST FLOOR HVAC PLAN VOID")])
def test_of_two_plans_nothing_tells_apart_neither_is_drawn(pair):
    rows = titled(*pair)
    assert len(rows) == 2 and all(not r["lines"] and "2 plans show this floor" in r["why_none"] and "cannot tell which one counts" in r["why_none"] for r in rows)


@pytest.mark.parametrize("pair", [("1ST FLOOR HVAC PLAN - EAST", "1ST FLOOR HVAC PLAN - WEST"), ("1ST FLOOR HVAC PLAN - PART 1", "1ST FLOOR HVAC PLAN - PART 2"), ("1ST FLOOR HVAC PLAN - AREA A", "1ST FLOOR HVAC PLAN - AREA B"),
                                  ("1ST FLOOR HVAC PLAN 1 OF 2", "1ST FLOOR HVAC PLAN 2 OF 2"), ("NORTH WING 1ST FLOOR HVAC PLAN", "EAST WING 1ST FLOOR HVAC PLAN"),
                                  ("1ST FLOOR HVAC PLAN - DUCTS", "1ST FLOOR HVAC PLAN - PIPING"), ("1ST FLOOR HVAC PLAN", "1ST FLOOR HVAC PIPING PLAN")])
def test_two_parts_of_a_floor_and_its_ducts_and_pipes_are_both_drawn(pair):
    assert [(len(r["lines"]), r.get("work_said")) for r in titled(*pair)] == [(1, None)] * 2


def test_the_smoke_removal_stands_beside_the_plan_of_the_floor_and_both_say_it():
    rows = titled("1ST FLOOR HVAC PLAN", "1ST FLOOR SMOKE REMOVAL PLAN")
    assert all(r["lines"] and "shows this floor too" in r["work_said"] for r in rows)


def test_a_part_gives_way_to_the_plan_of_the_whole_floor():
    whole, part = titled("1ST FLOOR HVAC PLAN", "1ST FLOOR HVAC PLAN - EAST")
    assert whole["lines"] and not part["lines"] and "a part of the floor" in part["why_none"]


def test_a_second_plan_nothing_could_be_drawn_from_is_said_on_the_lines_of_the_first():
    reg = {"usable": True, "rms_in": 0.2, "scale": 1.0, "dx": 0.0, "dy": 0.0}
    sh = lambda i, **k: dict({"page_id": f"m{i}", "sheet": f"M-{i}", "title": "1ST FLOOR HVAC PLAN", "trade": "mechanical", "floors": ["1"], "why_not": None, "file_name": "m.pdf", "regs": {"a1": reg}}, **k)       # noqa: E731
    run = {"lines": [duct((90, 0), (90, 50))], "heads": [], "unread": [], "orders": [], "why": None, "failed": False}
    a, b = RL.rows("filed", [sh(1), sh(2, regs={"a1": {"usable": False, "refused": "turned"}})], {"m1": run, "m2": run}, {"1": "a1"}, {"a1": 1.5}, lambda _s, _a: lambda _p: True)
    assert a["lines"] and "M-2 is titled for this floor too" in a["work_said"] and not b["lines"] and b["why_none"] == "turned"


# the fuzzer: any order, any extra word, any punctuation, plurals and abbreviations

def in_plain_words(why):
    """What the 3D shows of the reason: known to its table, and still about the plans of the floor."""
    from lib import plan_model3d_plain as PLAIN
    got = PLAIN.known(why)
    return bool(got) and got != PLAIN.PLACE and re.search(r"plan|drawn", got)


FLOOR_ = ["1ST FLOOR", "FIRST FLOOR", "1ST FL.", "FIRST FLR", "1ST FLOORS", "FLOOR 1", "LEVEL 1"]
TRADE_ = ["HVAC", "MECHANICAL", "MECH.", "HVAC", "A/C", "HEATING & COOLING", "DUCTWORK", "", "HEATING", "STEAM HEATING", "SUPPLY AIR"]
PLAN_ = ["PLAN", "PLANS", "PLN", "LAYOUT", "PLAN"]
NEW_ = ["NEW WORK", "PROPOSED", "NEW", "CONSTRUCTION", "NEW HVAC"]
GONE_ = ["DEMOLITION", "DEMO", "REMOVALS", "REMOVAL", "DEMO.", "DUCTS TO BE REMOVED", "DEMOLISHED WORK DASHED", "REMOVE EXISTING"]
OTHER_ = ["ALT", "ALT.", "ALT-1", "ALT. 2", "ALTERNATE", "ALTERNATE NO. 1", "ADD-ALTERNATE", "OPTION B", "SUPERSEDED", "VOID", "NOT IN CONTRACT", "N.I.C.", "BASE BID", "REV 3", "PHASE 1", "PHASE II", "PRIOR", "TEMPORARY", "EXISTING",
          "AS-BUILT", "RECORD", "NOT FOR CONSTRUCTION", "FOR REFERENCE ONLY", "TENANT", "2", "\u25a1", "SCHEME A", "BULLETIN #4", "ALTERED", "REFLECTED CEILING", "TOWER", "COORDINATION", "ISSUED 3/4", "SMOKE EVACUATION", "AFTER DEMOLITION",
          "SEE M-9 FOR NEW WORK", "ABANDONED", "OFFSET", "NOTE: 2; [A]", "NOTES & SCHEDULES", "DETAILS", "RISER DIAGRAM", "PARTIAL", "ENLARGED", "DEMOLITON"]
FINE_ = ["ALTERATION", "TYPICAL", "SYSTEM", "OVERALL"]


def mixed_up(rng, extra, whole=True):
    """A title of the 1st floor with these words somewhere in it. `whole`: a phrase stays one, else the words themselves are shuffled."""
    parts = [p for p in [rng.choice(FLOOR_), rng.choice(TRADE_), rng.choice(PLAN_), *extra] if p]
    if whole:
        rng.shuffle(parts)
    else:
        words = [w for p in parts[1:] for w in p.split()]
        rng.shuffle(words)
        parts = words[:len(words) // 2] + [parts[0]] + words[len(words) // 2:]
    t = parts[0]
    for p in parts[1:]:
        t += rng.choice([" ", " ", " - ", ", ", ": ", " / ", " & ", " AND ", "-", "\u2013"]) + p if rng.random() < 0.85 else f" ({p})"
    return rng.choice([str, str, str.title, str.lower])(t)


@pytest.mark.parametrize("sheet", [None, "MECHANICAL PLANS"])
def test_fuzz_no_second_plan_in_silence_and_no_false_reason(sheet):
    rng = random.Random(20261230)
    letters = "ABCDEFGHIKLMNOPRSTUVWXYZ"
    for n in range(4000):
        junk = lambda: "".join(rng.choice(letters) for _ in range(rng.randint(4, 9)))                            # noqa: E731
        kinds = []
        titles = []
        for _i in range(rng.choice([1, 2, 2, 2, 3])):
            k = {w for w in ("new", "gone", "other", "fine", "junk") if rng.random() < 0.3}
            extra = [x for w, some in (("new", NEW_), ("gone", GONE_), ("other", OTHER_), ("fine", FINE_)) if w in k for x in [rng.choice(some)]] + ([junk()] if "junk" in k else [])
            kinds.append((k, extra))
            titles.append(mixed_up(rng, extra, rng.random() < 0.7))
        rows = titled(*titles, on_one_sheet=sheet)
        assert len(rows) == len(titles), titles
        drawn = [r for r in rows if r["lines"]]
        assert len(drawn) <= 1 or any(r.get("work_said") and "this floor too" in r["work_said"] for r in drawn), (titles, [r["sheet"] for r in drawn])
        for r, (k, extra), t in zip(rows, kinds, titles):
            assert r["lines"] or r["why_none"] and in_plain_words(r["why_none"]), (t, r["why_none"])
            why = re.sub(r'\("[^"]*"\)', "", r["why_none"] or "")                      # a reason may quote another plan's title
            if DEMO in why:
                assert "gone" in k and not {"new", "junk"} & k, t
            if k <= {"gone"} and set(extra) & {"DEMOLITION", "DEMO", "REMOVALS", "DEMO."}:
                assert not r["lines"], t
            assert "alternate" not in why or re.search(r"ALTERNATE|OPTION|SCHEME|ALT", t.upper()), t
        plain = [r for r, (k, _e) in zip(rows, kinds) if k <= {"fine"}]
        if len(plain) == 1 and all(k & {"other", "junk", "gone"} for k, _e in kinds if not k <= {"fine"}):
            assert plain[0]["lines"], titles                   # the one plan titled as nothing else is there


ALSO_ = ["AND DETAILS", ", NOTES & SCHEDULES", " AND RISER DIAGRAM", "WITH LEGEND", "& SECTIONS", "WITH HVAC NOTES", "- DETAILS", "NOTES", "SCHEDULE"]
AREA_ = ["- PART A", "- PART B", "- EAST WING", "- WEST WING", ", AREA 2", "- NORTH", "- QUADRANT III", "- PART ONE", "FROM GRID A TO F"]
OUT_ = ["DUST REMOVAL", "GREASE REMOVAL", "ODOR REMOVAL", "CO REMOVAL", "SMOKE REMOVAL"]
MARKED_ = ["- VOID", "- SUPERSEDED", "(N.I.C.)", "- ALT.", "- NOT FOR CONSTRUCTION", "- TEMPORARY", "DEMOLITON", "- DEMOLITION BY OTHERS", "(DEMOLITION BY OTHERS)", "- ZQXV"]


def the_set(*pages):
    """The rows of a set of these sheets, [(number, title)], as the reading makes them: each that is read draws a duct of its own."""
    ps = [{"page_id": f"p{i}", "sheet_number": n, "sheet_title": t, "discipline": {"M": "ME", "A": "AR", "P": "PL"}[n[0]], "file_name": "m.pdf"} for i, (n, t) in enumerate(pages)]
    reg = {"a1": {"usable": True, "rms_in": 0.2, "scale": 1.0, "dx": 0.0, "dy": 0.0}}
    sheets, runs = [], {}
    for i, q in enumerate(DU.trade_sheets(ps)):
        why = None if q["floors"] else getattr(DU, "UNSURE_FLOOR", "") if re.search(r"FL|1ST", q["title"]) else "its title names no floor that could be read"
        sheets.append({**{k: q[k] for k in ("page_id", "sheet", "title", "trade", "floors")}, "why_not": why, "file_name": "m.pdf", "regs": reg})
        runs[q["page_id"]] = {"lines": [duct((90 * i, 0), (90 * i, 50))], "heads": [], "unread": [], "orders": [], "why": None, "failed": False}
    rows = RL.rows("filed", sheets, runs, {"1": "a1"}, {"a1": 1.5}, lambda _s, _a: lambda _p: True)
    return rows + RL.other_rows([("filed", ps)], rows + [{"track": "filed"}]), RL.looked([("filed", ps)])


def test_fuzz_every_sheet_of_a_trade_that_names_a_floor_and_says_plan_is_drawn_or_says_why():
    from lib import plan_model3d_plain as PLAIN
    rng = random.Random(20261231)
    for _n in range(2500):
        pages, says = [], []
        for i in range(rng.choice([1, 1, 2, 3])):
            k = {w for w in ("before", "also", "area", "out", "marked", "gone") if rng.random() < (0.12 if w in ("before", "gone") else 0.3)}
            pick = lambda w, some: [rng.choice(some)] if w in k else []                                              # noqa: E731, B023
            t = " ".join([*pick("before", ["PARTIAL", "ENLARGED", "NOTES AND", "SCHEDULES &"]), rng.choice(FLOOR_[:4]), *(pick("out", OUT_) or [rng.choice(["HVAC", "MECHANICAL", "HEATING", "DUCTWORK", "HOT WATER HEATING"])]),
                          *pick("gone", ["DEMOLITION"]), "PLAN", *pick("also", ALSO_), *pick("area", AREA_), *pick("marked", MARKED_)])
            pages.append((f"M-{i}" if rng.random() < 0.93 else rng.choice([f"A-{i}", f"P-{i}"]), t))
            says.append(k)
        rows, _looked = the_set(*pages)
        for i, ((no, t), k) in enumerate(zip(pages, says)):
            mine = [r for r in rows if r["page_id"] == f"p{i}"]
            if no[0] != "M" and "MECHANICAL" not in t and "HVAC" not in t and "DUCT" not in t:
                continue                                                 # an architect's or a plumber's sheet that does not say it is of this trade
            assert len(mine) == 1, (no, t)
            r, others = mine[0], [q for q in rows if q["page_id"] != f"p{i}"]
            if r["lines"]:
                assert "gone" not in k, t
                for w in ("VOID", "SUPERSEDED", "N.I.C.", "ALT.", "NOT FOR CONSTRUCTION", "TEMPORARY", "DEMOLITON", "DEMOLITION BY OTHERS", "ZQXV"):
                    assert w not in t or w in (r.get("work_said") or ""), (t, r.get("work_said"))
                for q in others:
                    parts = "area" in k and "area" in says[int(q["page_id"][1:])] or not q["lines"]
                    assert parts or "this floor too" in r["work_said"], (t, q["sheet_title"])
                continue
            why = r["why_none"]
            assert PLAIN.known(why), (t, why)
            assert ("names no floor" not in why) and ("numbered with" in why) == (no[0] != "M"), (no, t, why)
            assert why != DU.UNSURE_FLOOR or RL._unknown(t), (t, why)
            assert "demolition" not in why or "gone" in k, (t, why)
            assert "only a part" not in why or {"area", "before"} & k, (t, why)
            assert "is the plan of this floor" not in why or any(q["lines"] for q in others), (t, why)
            assert "cannot tell which one counts" not in why or others, (t, why)
            for q in re.findall(r'also says "([^"]*)"', why):
                assert all(w in t.upper() for w in q.split(", ")), (t, why)


@pytest.mark.parametrize("title, floors", [("FIRST FLOOR HVAC PLAN AND DETAILS", ["1"]), ("FIRST FLOOR HVAC PLAN, NOTES & SCHEDULES", ["1"]), ("FIRST FLOOR SPRINKLER PLAN AND RISER DIAGRAM", ["1"]),
                                           ("CELLAR AND FIRST FLOOR HVAC PLAN WITH LEGEND", []), ("PARTIAL FIRST FLOOR HVAC PLAN", ["1"]), ("GROUND FLOOR HVAC PLAN - PART B", ["ground"]), ("ROOF HVAC PLAN & DETAILS", ["roof"])])
def test_a_plan_of_a_floor_is_read_whatever_else_is_on_its_sheet(title, floors):
    page = {"page_id": "m", "sheet_number": "SP-1" if "SPRINKLER" in title else "M-1", "sheet_title": title}
    assert [s["floors"] for s in DU.trade_sheets([page])] == [floors]


def test_the_reading_says_of_a_floor_it_cannot_tell_that_it_cannot_tell(monkeypatch):
    refs = REFS[:1] + [ref("M-101", "FIRST FLOOR HVAC PLAN FROM GRID A TO F", "ME"), ref("M-102", "HVAC PLANS", "ME"), ref("M-103", "MECHANICAL CELLAR AND 1ST FLOOR", "ME")]
    _s, rows = read({"A-101": arch("1"), "M-101": hvac((None, None)), "M-102": hvac((None, None)), "M-103": hvac((None, None))}, refs, monkeypatch=monkeypatch)
    why = {r["sheet"]: r["why_none"] for r in rows if not r["lines"]}
    assert why == {"M-101": DU.UNSURE_FLOOR, "M-102": DU.NO_FLOOR, "M-103": DU.UNSURE_FLOOR}        # the last names two floors: a title that names a floor is never said to name none


def test_notes_and_diagrams_are_no_plans_and_the_3d_does_not_say_that_the_set_has_no_mechanical_sheet():
    from lib import plan_model3d_plain as PLAIN, plan_model3d_systems as SYS
    rows, looked = the_set(("M-1", "HVAC NOTES AND SCHEDULES"), ("M-2", "FIRST FLOOR MECHANICAL RISER DIAGRAM"))
    assert rows == [] and looked[0]["aside"] == {"mechanical": ["M-1", "M-2"]}
    said = {r["what"]: r["why"] for r in SYS._never_read(looked)}
    assert len(said) == 2 and any("no sprinkler plan was found" in w for w in said.values()) and not any("no mechanical" in w for w in said.values())
    ours = next(w for w in said.values() if "M-1" in w)
    assert "M-1, M-2" in ours and "names the plan of a floor" in ours and all(PLAIN.known(w) == w for w in said.values())


@pytest.mark.parametrize("number, title, why", [("A-7", "1ST FLOOR HVAC PLAN", "sheets of another trade"), ("P-7", "1ST FLOOR PLUMBING AND HVAC PLAN", "sheets of another trade"), ("M-7", "1ST FLOOR MECHANICAL SLEEVE PLAN", "sleeve plan"),
                                                ("A-7", "ROOF AND MECHANICAL BULKHEAD PLAN", None), ("A-7", "CELLAR AND MECHANICAL ROOM PLAN", None)])
def test_a_sheet_of_the_trade_that_is_not_read_says_why(number, title, why):
    rows, _looked = the_set((number, title))
    assert [(r["sheet"], r["trade"], bool(r["lines"]), why in r["why_none"]) for r in rows] == ([(number, "mechanical", False, True)] if why else [])


def test_a_plan_of_deductions_is_no_plan_of_ducts():
    pages = [{"page_id": t, "sheet_number": "Z-1", "sheet_title": t} for t in ("1ST FLOOR DEDUCTIONS PLAN", "FLOOR AREA & DEDUCTIONS DIAGRAMS")]
    assert DU.trade_sheets(pages) == [] == DU.set_aside(pages)


@pytest.mark.parametrize("word", ["VOID", "SUPERSEDED", "N.I.C.", "ALT.", "NOT FOR CONSTRUCTION", "TEMPORARY", "DEMOLITON", "ZQXV", "DEMOLITION BY OTHERS"])
def test_a_plan_that_is_alone_is_drawn_and_what_else_its_title_says_is_said(word):
    row, = titled(f"FIRST FLOOR HVAC PLAN - {word}")
    assert row["lines"] and f'its title also says "{word}"' in row["work_said"]
    new, void = titled("1ST FLOOR HVAC PLAN", "2ND FLOOR HVAC PLAN", on_one_sheet=f"HVAC PLANS - {word}")
    assert not new["lines"] or f'the sheet\'s title also says "{word}"' in new["work_said"]


@pytest.mark.parametrize("other", ["HEATING", "HOT WATER HEATING", "SUPPLY AIR", "STEAM HEATING", "DUST REMOVAL", "SMOKE REMOVAL", "VENTILATION"])
@pytest.mark.parametrize("one", ["HVAC", "DUCTWORK"])
def test_plans_of_different_systems_of_a_floor_are_both_drawn_and_say_so(one, other):
    rows = titled(f"FIRST FLOOR {one} PLAN", f"FIRST FLOOR {other} PLAN")
    assert all(r["lines"] and "shows this floor too" in r["work_said"] and "may be drawn on both" in r["work_said"] for r in rows)


@pytest.mark.parametrize("title", ["FIRST FLOOR HVAC PLAN - PART A", "FIRST FLOOR HVAC PLAN - EAST WING", "PARTIAL FIRST FLOOR HVAC PLAN"])
def test_a_part_that_is_alone_is_drawn_and_says_that_it_is_a_part(title):
    row, = titled(title)
    assert row["lines"] and "only a part of the floor" in row["work_said"]


@pytest.mark.parametrize("title", ["FIRST FLOOR DUST REMOVAL PLAN", "FIRST FLOOR GREASE REMOVAL EXHAUST PLAN", "1ST FLOOR ODOR REMOVAL PLAN", "FIRST FLOOR CO REMOVAL PLAN"])
def test_what_is_taken_out_of_the_air_is_no_demolition(title):
    row, = titled(title)
    assert row["lines"] and not row.get("work_said")


def test_the_reasons_are_true_of_a_turned_sheet_of_a_plan_beside_it_and_of_walls_in_a_picture():
    from lib import plan_model3d_plain as PLAIN
    assert "turned" in PLAIN.plain("it is drawn turned") and PLAIN.plain("it is drawn turned") != PLAIN.PLACE
    a, b = titled("1ST FLOOR HVAC PLAN: BASE BID", "1ST FLOOR HVAC PLAN - ALTERNATE", on_one_sheet="FIRST FLOOR HVAC PLANS")
    for r in titled("1ST FLOOR HVAC PLAN", "1ST FLOOR HVAC PLAN - ALTERNATE", on_one_sheet="FIRST FLOOR: HVAC PLANS") + [a, b]:
        assert "another sheet" not in PLAIN.plain(r["why_none"] or "")
    assert "another sheet" not in PLAIN.plain('it is titled as an alternate plan, and M-101 ("1ST FLOOR HVAC PLAN: BASE BID") is the plan of this floor')
    said = PLAIN.plain("no wall could be read: A-101: the plan is a picture; A-102: no wall legend on this sheet to bound a wall's thickness")
    assert "some of these" in said and "legend" in said
    assert "some" not in PLAIN.plain("no wall could be read: the plan is a picture")


def test_the_lines_of_such_a_plan_say_it_in_the_model():
    import test_model3d_shows_the_trades_and_the_structure as V
    said = "M-1 is titled as an alternate plan: it may not show what will be built."
    row = lambda **k: V.lines("FLOOR_2", "mechanical", [{"pts": [[300, 300], [600, 300]], "size": "12x8", "width_pt": 12.0}], **k)                      # noqa: E731
    (plain,), (told,) = (V.of(V.build(line_rows=[r]), "duct run") for r in (row(), row(work_said=said)))
    assert "place_note" not in plain and told["place_note"] == said


# ── nothing is left out without a word ──────────────────────────────────────

def test_a_floor_the_sheets_title_names_and_no_plan_is_found_for_says_so(monkeypatch):
    refs = REFS[:2] + [ref("M-101", "FIRST, SECOND AND THIRD FLOOR HVAC PLANS", "ME")]
    _s, rows = read({"A-101": arch("1"), "A-102": arch("2"), "M-101": hvac()}, refs, monkeypatch=monkeypatch)
    assert [(r["levels"], len(r["lines"])) for r in rows] == [(["FLOOR_1"], 1), (["FLOOR_2"], 1), (["FLOOR_3"], 0)]
    assert "title names this floor" in rows[2]["why_none"] and not rows[2]["not_read"]


def test_a_duct_that_begins_on_the_plan_and_ends_past_its_edge_is_drawn_and_one_beside_it_is_counted():
    here = lambda p: True if p[0] < 50 else None                                                                    # noqa: E731
    row, = sheet_rows([duct((0, 0), (0, 50)), duct((40, 90), (400, 90))] + [duct((100 + 20 * i, 0), (100 + 20 * i, 50)) for i in range(20)], ["5"], here)
    assert len(row["lines"]) == 2 and row["beyond"] == 20 and any("20 lines" in t for t in row["notes"])


def test_a_duct_of_one_plan_of_a_sheet_that_goes_past_its_edge(monkeypatch):
    m = hvac()
    for x in (300, 420, 540):                              # from the second plan down past its lower wall
        m.register(x, TWO[1] + 190)
        m.register(x, TWO[1] + 390)
        m.pen((x, TWO[1] + 193.5), (x, TWO[1] + 386.5))
        m.word("6X6", x + 10, TWO[1] + 260)
    _s, rows = read({"A-101": arch("1"), "A-102": arch("2"), "M-101": m}, REFS, monkeypatch=monkeypatch)
    assert [len(r["lines"]) for r in rows] == [1, 4]


@pytest.mark.parametrize("noted, floors, notes", [((4, 5), {("FLOOR_3", "FLOOR_4"): 1, ("FLOOR_4",): 1}, 0), ((5,), {("FLOOR_3", "FLOOR_4"): 2}, 1), ((3, 4), {("FLOOR_3", "FLOOR_4"): 2}, 0)])
def test_an_offset_noted_for_some_floors_is_on_those_of_them_the_plan_is_for(noted, floors, notes):
    rows = sheet_rows([duct((0, 0), (0, 50)), duct((90, 0), (90, 50), floors=noted)], ["3", "4"])
    assert {tuple(r["levels"]): len(r["lines"]) for r in rows} == floors
    assert sum(len(r["notes"]) for r in rows) == notes and all("floor 5" in t for r in rows for t in r["notes"])


def test_a_riser_that_goes_down_at_the_upper_floor_of_a_plan_is_on_the_lower_one_too():
    """"3FL 8X8 DN": it comes from the 2nd floor, whose duct to it is the one the plan of both floors draws. An offset between two risers is on the floors of both."""
    says = lambda *q: {"says": [{"floors": list(f), "way": w} for f, w in q]}                                       # noqa: E731
    assert RL._floors_noted(says(((3,), "down"), ((3,), "up"), ((4,), "up"))) == (2, 3, 4)
    assert RL._floors_noted(says(((7,), "up"))) == (7,)
    assert RL._floors_noted({"says": [{"floors": [], "way": "down"}]}) is None


def test_a_typical_plan_whose_every_line_is_noted_for_one_floor_says_so_of_the_other():
    rows = sheet_rows([duct((90, 0), (90, 50), floors=(4,))], ["3", "4"])
    assert sorted((r["levels"], len(r["lines"]), bool(r["why_none"])) for r in rows) == [(["FLOOR_3"], 0, True), (["FLOOR_4"], 1, False)]


# ── the architect's plan of the existing building ───────────────────────────

def test_an_architects_plan_of_the_existing_building_is_used_and_said(monkeypatch):
    refs = [ref("A-101", "EXISTING FIRST FLOOR PLAN", "AR"), ref("M-101", "FIRST FLOOR HVAC PLAN", "ME")]
    pages = lambda: {"A-101": arch("1", title="EXISTING FIRST FLOOR PLAN"), "M-101": one_plan("1ST FLOOR HVAC PLAN")}      # noqa: E731
    for page_of in ({}, {"1": "A-101"}):
        _s, (row,) = read(pages(), refs, page_of=page_of, monkeypatch=monkeypatch)
        assert row["lines"] and "existing building" in row["work_said"] and "A-101" in row["work_said"]


def both(titles):
    p = Page()
    for t, at in zip(titles, (ONE, TWO)):
        p.walls("1" if at is ONE else "2", *at)            # the plan as it is and as it will be: other walls
        if t:
            p.titled(t, at[0], at[1] + UNDER)
    return p


def test_the_floor_as_it_is_and_as_it_will_be_on_one_architects_sheet(monkeypatch):
    refs = [ref("A-101", "EXISTING AND PROPOSED FIRST FLOOR PLANS", "AR"), ref("M-101", "FIRST FLOOR HVAC PLAN", "ME")]
    m = one_plan("1ST FLOOR HVAC PLAN", "2")
    _s, (row,) = read({"A-101": both(("EXISTING FIRST FLOOR PLAN", "PROPOSED FIRST FLOOR PLAN")), "M-101": m}, refs, page_of={}, monkeypatch=monkeypatch)
    assert ends(row) == [[(324, 600), (636, 600)]] and not row.get("work_said")
    # and where the titles on it do not tell which is which, neither is used
    _s, (row,) = read({"A-101": both((None, None)), "M-101": m}, refs, page_of={}, monkeypatch=monkeypatch)
    assert not row["lines"] and row["why_none"]
