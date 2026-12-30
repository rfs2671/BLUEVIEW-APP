"""A SET WITHOUT A PLUMBING PLAN HAS ITS DUCTS AND SPRINKLER PIPES IN THE 3D, on made-up plans (no customer drawing), by the reading's own way: job_of, make, the
process, the lines, other_rows, kept, looked. Nothing of it reaches the sleeve screen, and a place that is not proven is not drawn."""
from __future__ import annotations

import asyncio
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_each_plan_of_a_sheet_lies_on_its_own_floor import NOTE, ONE, UNDER, Page, arch, ref  # noqa: E402
from lib import plan_model3d_plain as PLAIN, plan_page, plan_run_lines as RL, plan_set_health as H, plan_sleeve_places as P, plan_sleeve_store as SV  # noqa: E402

SPR = {"1": "1ST FLOOR SPRINKLER PLAN", "2": "2ND FLOOR SPRINKLER PLAN"}


def sprinkler(floor, scale=NOTE):
    p = Page()
    p.walls(floor, *ONE)
    x0, y0 = ONE
    p.pen((x0 + 80, y0 + 150), (x0 + 680, y0 + 150), 2.0)
    for x in (130, 280, 430, 580):
        p.pen((x0 + x, y0 + 150), (x0 + x, y0 + 70), 2.0)
        p.ring(x0 + x, y0 + 66, 4.0)
        p.ring(x0 + x, y0 + 66, 2.0)
    p.word('2"', x0 + 205, y0 + 144)
    p.titled(SPR[floor], x0, y0 + UNDER, scale)
    return p


def duct(floor, title=None):
    p = Page()
    p.walls(floor, *ONE)
    p.run(320, 190)
    p.titled(title or f"FLOOR {floor} HVAC PLAN", ONE[0], ONE[1] + UNDER)
    return p


A1, A2 = ref("A-101", "FIRST FLOOR PLAN", "AR"), ref("A-102", "SECOND FLOOR PLAN", "AR")
SP1, SP2 = ref("SP-101", SPR["1"], "SP"), ref("SP-102", SPR["2"], "SP")
PAGES = {"A-101": lambda: arch("1"), "A-102": lambda: arch("2"), "SP-101": lambda: sprinkler("1"), "SP-102": lambda: sprinkler("2"), "M-201": lambda: duct("1"), "O-101": lambda: arch("1")}
#: the one row the stack step writes of a set it found no pipe in, as it stands beside the rows of any set
NO_STACK = {"record_type": "stack_crosscheck", "summary": {}}


class Reading:
    """The steps of the reading that lead to the lines, over made-up pages. Only the opening of a file and the pool of processes are stand-ins."""

    def __init__(self, monkeypatch, folder, pages=None, memory=64 << 30):
        self.pages, self.folder, self.numbers, self.opened = dict(PAGES, **(pages or {})), folder, {}, []
        self.pdf = folder / "made-up.pdf"
        self.pdf.write_bytes(b"x")
        monkeypatch.setattr(plan_page, "PlanPage", lambda _path, number, cache_dir=None: self.page(self.numbers[number]))
        monkeypatch.setattr(H, "_memory_headroom_bytes", lambda *a: memory)
        monkeypatch.setattr(H, "_stop_pool", lambda pool, _fine=False: pool.shutdown(wait=False))

    def page(self, name):
        p = self.pages[name]
        if isinstance(p, Exception):
            raise p
        p = p()
        p.path = str(self.pdf)
        return p

    def job(self, by_track, stacks=(), structure=()):
        by_track = [(t, [dict(r, file_id="f", page_number=self.numbers_of(r["page_id"])) for r in refs]) for t, refs in by_track]
        return by_track, SV.job_of(by_track, list(stacks), list(structure), None)

    def numbers_of(self, name):
        n = next((k for k, v in self.numbers.items() if v == name), len(self.numbers) + 1)
        self.numbers[n] = name
        return n

    def run(self, by_track, stacks=(), before=()):
        by_track, job = self.job(by_track, stacks)

        def open_page(p):
            self.opened.append(p["page_id"])
            return self.page(p["page_id"])
        look = lambda _p: SimpleNamespace(path=str(self.pdf), close=lambda: None)                                  # noqa: E731
        got = asyncio.run(SV.make(job, open_page, str(self.folder), look=look, make_pool=ThreadPoolExecutor))
        lines, failed = list(got.get("lines") or ()), bool(got.get("lines_failed"))        # as server._plan_glyph_pass goes on
        lines += RL.other_rows(by_track, lines) if not failed else []
        rows = RL.kept(lines, list(before), [str(p["page_id"]) for _t, ps in by_track for p in ps], failed=failed)
        return got, rows, RL.looked(by_track, failed=failed)


@pytest.mark.parametrize("memory", [64 << 30, 0])
@pytest.mark.parametrize("stacks", [(), (NO_STACK,)])
def test_an_architects_plan_and_a_sprinkler_plan_alone_have_their_pipes(monkeypatch, tmp_path, memory, stacks):
    got, rows, looked = Reading(monkeypatch, tmp_path, memory=memory).run([("filed", [A1, A2, SP1, SP2])], stacks)
    assert got["docs"] == [] and not got.get("lines_failed")
    assert [(r["sheet"], r["levels"], r["arch_page_id"], bool(r["lines"]), r["why_none"]) for r in rows] == [
        ("SP-101", ["FLOOR_1"], "A-101", True, None), ("SP-102", ["FLOOR_2"], "A-102", True, None)]
    assert all(len(r["heads"]) == 4 for r in rows) and [r["looked"] for r in looked] == ["read"]


def test_the_pages_it_opened_in_the_process_are_told(monkeypatch, tmp_path):
    got, _rows, _looked = Reading(monkeypatch, tmp_path).run([("filed", [A1, A2, SP1, SP2])])
    assert set(got["opened"]) == {"A-101", "A-102", "SP-101", "SP-102"} and got["unfetched"] == []


def pipes_of(track):
    """A plumbing row that puts the first floor on its plan, as the stack step writes it."""
    return {"record_type": "stack_sheet", "track": track, "status": "no_tags", "plumbing_page_id": "P-101", "plumbing_sheet": "P-101", "plumbing_file": "made-up.pdf", "plumbing_page": 1, "level": "FLOOR_1",
            "a_sheet": None, "registration": None}


def test_a_set_with_plumbing_and_one_without_each_have_their_lines(monkeypatch, tmp_path):
    other = ref("O-101", "FIRST FLOOR PLAN", "AR")
    filed, later = [A1, SP1, ref("P-101", "FIRST FLOOR PLUMBING PLAN", "PL")], [dict(other, sheet_number="A-101"), ref("M-201", "FIRST FLOOR HVAC PLAN", "ME")]
    r = Reading(monkeypatch, tmp_path, {"P-101": lambda: arch("1", title="1ST FLOOR PLUMBING PLAN")})
    _by, job = r.job([("filed", filed), ("post_co", later)], [pipes_of("filed")])
    assert [t["track"] for t in job["tracks"]] == ["filed"] and [t["track"] for t in job["lines_only"]] == ["post_co"]
    got, rows, _looked = r.run([("filed", filed), ("post_co", later)], [pipes_of("filed")])
    assert {(x["track"], x["sheet"], x["arch_page_id"]) for x in rows if x["lines"]} == {("filed", "SP-101", "A-101"), ("post_co", "M-201", "O-101")}
    assert not any(d.get("track") == "post_co" for d in got["docs"])


@pytest.mark.parametrize("stacks", [(), ("filed",), ("filed", "post_co")])
def test_a_sheet_that_two_sets_share_is_said_once_in_each(monkeypatch, tmp_path, stacks):
    shared, other = ref("M-201", "FIRST FLOOR HVAC PLAN", "ME"), dict(ref("O-101", "FIRST FLOOR PLAN", "AR"), sheet_number="A-101")
    r = Reading(monkeypatch, tmp_path, {"P-101": lambda: arch("1", title="1ST FLOOR PLUMBING PLAN")})
    pipes = [ref("P-101", "FIRST FLOOR PLUMBING PLAN", "PL")] if stacks else []
    _got, rows, _looked = r.run([("filed", [A1, shared] + pipes), ("post_co", [other, shared] + pipes)], [pipes_of(t) for t in stacks])
    assert [(x["track"], x["sheet"], x["arch_page_id"], bool(x["lines"]), x["why_none"]) for x in sorted(rows, key=lambda x: x["track"])] == [
        ("filed", "M-201", "A-101", True, None), ("post_co", "M-201", "O-101", True, None)]


def test_the_sleeve_screen_names_a_sheet_that_two_sets_share_once(monkeypatch, tmp_path):
    shared, pipes = ref("M-201", "FIRST FLOOR HVAC PLAN", "ME"), ref("P-101", "FIRST FLOOR PLUMBING PLAN", "PL")
    other = dict(ref("O-101", "FIRST FLOOR PLAN", "AR"), sheet_number="A-101")
    r = Reading(monkeypatch, tmp_path, {"P-101": lambda: arch("1", title="1ST FLOOR PLUMBING PLAN")})
    _by, job = r.job([("filed", [A1, shared, pipes]), ("post_co", [other, shared, pipes])], [pipes_of("filed"), pipes_of("post_co")])
    assert [p["page_id"] for p in job["pages"]] == ["A-101", "M-201", "P-101", "O-101"]
    for t in job["tracks"]:
        held, own = SV._read_set(t, job, lambda p: r.page(p["page_id"]))
        assert [s["sheet"] for s in held["trades"]["sheets"]] == ["M-201"] and len(own) == 3
        assert all([s["sheet"] for s in d["duct_info"]["sheets"]].count("M-201") <= 1 for d in SV.floors(held))


def test_the_job_of_a_set_with_plumbing_is_what_it_was(monkeypatch, tmp_path):
    _by, job = Reading(monkeypatch, tmp_path).job([("filed", [A1, SP1])], [pipes_of("filed")])
    assert set(job) == {"tracks", "pages"}
    _by, job = Reading(monkeypatch, tmp_path).job([("filed", [A1])])                                  # and a set with nothing that runs is no work
    assert set(job) == {"tracks", "pages"} and job["tracks"] == []


@pytest.mark.parametrize("memory", [64 << 30, 0])
def test_what_fails_is_said_and_costs_the_sleeve_screen_nothing(monkeypatch, tmp_path, memory):
    def broken(**_k):
        raise RuntimeError("no")
    monkeypatch.setattr(P, "read_sheets", broken)
    before = [{"record_type": RL.RECORD, "track": "filed", "page_id": "SP-101", "sheet": "SP-101", "levels": ["FLOOR_1"], "lines": [{"pts": [[0, 0], [9, 9]]}], "trade": "sprinkler"}]
    got, rows, _looked = Reading(monkeypatch, tmp_path, memory=memory).run([("filed", [A1, SP1, SP2])], before=before)
    assert got["docs"] == []                                                                          # and no failure of a drawing nobody could have
    by = {r["sheet"]: r for r in rows}
    assert by["SP-101"]["lines"] and not by["SP-102"]["lines"] and "could not be read" in by["SP-102"]["why_none"]      # the earlier reading's lines stay


def test_a_process_that_dies_leaves_a_word_for_each_sheet(monkeypatch, tmp_path):
    def dead(*_a, **_k):
        raise OSError("no process")
    r = Reading(monkeypatch, tmp_path)
    by, job = r.job([("filed", [A1, SP1])])
    look = lambda _p: SimpleNamespace(path=str(r.pdf), close=lambda: None)                                        # noqa: E731
    got = asyncio.run(SV.make(job, look, str(tmp_path), look=look, make_pool=dead))
    assert got["docs"] == [] and got["lines_failed"] and [x["not_read"] for x in got["lines"]] == [True]


@pytest.mark.parametrize("what", ["no new process", "no end to the old one"])
def test_a_finished_sleeve_drawing_is_not_lost_with_the_process_of_the_lines(monkeypatch, tmp_path, what):
    """The process dies at the set without plumbing, and no other can be made: what was read before it is handed back."""
    made = []

    def pool(n):
        if made and what == "no new process":
            raise OSError("no process can be made")
        made.append(ThreadPoolExecutor(n))
        return made[-1]

    def dies(*_a, **_k):
        raise MemoryError
    if what != "no new process":
        def stays(*_a):
            raise RuntimeError("can't start new thread")
        monkeypatch.setattr(H, "_stop_pool", stays)
    monkeypatch.setattr(SV, "_in_process", lambda _f: {"docs": [{"made": True}], "opened": ["A-101"]})
    monkeypatch.setattr(SV, "_without_plumbing_in_process", dies)
    r = Reading(monkeypatch, tmp_path)
    _by, job = r.job([("filed", [A1, SP1])])
    job["tracks"] = job["tracks"] or [{"track": "owner", "page_ids": [], "plumbing": [], "structure": [], "titles": {}, "floor_names": {}, "holes": []}]
    look = lambda _p: SimpleNamespace(path=str(r.pdf), close=lambda: None)                                        # noqa: E731
    got = asyncio.run(SV.make(job, look, str(tmp_path), look=look, make_pool=pool))
    for p in made:
        p.shutdown(wait=False)
    assert got["docs"] == [{"made": True}] and got["opened"][0] == "A-101"


def test_a_reading_of_such_a_set_that_hangs_is_ended_and_the_other_sets_lines_stand(monkeypatch, tmp_path):
    import threading
    go_on, real = threading.Event(), SV._without_plumbing
    monkeypatch.setattr(SV, "LINES_S", 1.0)
    monkeypatch.setattr(SV, "_without_plumbing", lambda *a: go_on.wait(20) and real(*a))
    try:
        got, rows, _looked = Reading(monkeypatch, tmp_path).run([("filed", [A1, SP1])])
    finally:
        go_on.set()
    assert got["docs"] == [] and [(r["sheet"], r["lines"], r["not_read"]) for r in rows] == [("SP-101", [], True)]


# ── as strict as beside the pipes ──

@pytest.mark.parametrize("pages, refs, why", [
    ({"SP-101": lambda: sprinkler("1", scale='SCALE: 1/4" = 1\'-0"')}, [A1, SP1], "contradict"),
    ({"SP-101": lambda: sprinkler("1", scale=None), "A-101": lambda: no_scale()}, [A1, SP1], "scale"),
    ({}, [A2, SP1], "no architect's plan of this floor"),
    ({"SP-101": lambda: sprinkler("2")}, [A1, SP1], ""),
    ({}, [A1, ref("A-111", "FIRST FLOOR PLAN", "AR"), SP1], "architect's plan"),
])
def test_what_is_not_proven_is_not_drawn_and_says_why(monkeypatch, tmp_path, pages, refs, why):
    _got, rows, _looked = Reading(monkeypatch, tmp_path, dict({"A-111": lambda: arch("1")}, **pages)).run([("filed", refs)], (NO_STACK,))
    row, = rows
    assert not row["lines"] and row["why_none"] and re.search(why, row["why_none"]), row["why_none"]
    assert PLAIN.known(row["why_none"]), row["why_none"]                                             # and the 3D says it in its own words


def test_a_printed_scale_that_other_sheets_contradict_is_not_used_again_for_the_lines(monkeypatch, tmp_path):
    said, real = "the grid dimensions of S-101 give A-101 more than one scale", P.read_sheets
    monkeypatch.setattr(P, "read_sheets", lambda **k: dict(real(**k), scales={}, scale_notes={"A-101": {"ok": False, "text": said}}))
    _got, (row,), _looked = Reading(monkeypatch, tmp_path).run([("filed", [A1, SP1])], (NO_STACK,))
    assert not row["lines"] and row["why_none"] == said
    assert "do not agree on the scale" in PLAIN.known(said)
    P_, refs = {}, {}
    out = {"scales": {"a": 1.0}, "scale_notes": {}}
    P._settle_scales(out, P_, {"a": [(2.0, "M-1")]}, refs)                                           # and the other sentence of that step
    assert "do not agree on the scale" in PLAIN.known(out["scale_notes"]["a"]["text"])


def no_scale():
    p = Page()
    p.walls("1", *ONE)
    p.titled("FLOOR 1", ONE[0], ONE[1] + UNDER, None)
    return p
