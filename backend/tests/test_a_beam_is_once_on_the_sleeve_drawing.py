"""The sleeve drawing puts the beams it reads itself beside those the structural reading stored. One beam both have is there once, also when one of the
two reads its end a little further on (into the hook of a bar); two beams of one mark are two. Made-up beams only."""
import os
import random
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_sleeve_shop_drawing_places as T  # noqa: E402
from lib import plan_sleeve_places as P  # noqa: E402

PPI = 1.5
REG = {"usable": True, "turned": None, "dx_pt": 0.0, "dy_pt": 0.0, "ratio": 1.0, "a": 1.0, "b": 0.0, "dx": 0.0, "dy": 0.0}


def _box(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def _drawn(monkeypatch, stored, read):
    """The tags on the sheet: the stored beams, and what the sleeve drawing adds of its own."""
    monkeypatch.setattr(P, "to_arch", lambda x, y, reg: (x, y))
    here = [{"id": f"m{k}", "kind": "beam", "tag": t, "polygon_pt": q} for k, (t, q) in enumerate(stored)]
    S = SimpleNamespace(members={"5": [{"s_sheet": {"page_id": "s5", "sheet_number": "S-500"}, "registration": REG, "a_sheet": {"page_id": "a5"}}]},
                        beams={"s5": {"beams": [{"mark": t, "polygon_s": q} for t, q in read], "unread": []}})
    monkeypatch.setattr(P, "_page", lambda r: "a5")
    out, _unread = P._beams(S, "5", "a5", PPI, here)
    return [b["tag"] for b in out]


STORED = _box(100, 200, 320, 218)


@pytest.mark.parametrize("read", (_box(100, 200, 320, 218), _box(100, 200, 334, 219), _box(88, 199, 310, 218), _box(120, 200, 300, 218)))
def test_one_beam_read_two_ways_is_drawn_once(monkeypatch, read):
    assert _drawn(monkeypatch, [("5BM-9", STORED)], [("5BM-9", read)]) == []


@pytest.mark.parametrize("read", (_box(320, 200, 540, 218), _box(100, 240, 320, 258), _box(200, 100, 218, 330), _box(100, 200, 320, 236)))
def test_another_beam_of_the_same_mark_is_not_lost(monkeypatch, read):
    assert _drawn(monkeypatch, [("5BM-9", STORED)], [("5BM-9", read)]) == ["5BM-9"]


def test_another_mark_on_the_same_band_is_not_lost(monkeypatch):
    assert _drawn(monkeypatch, [("5BM-9", STORED)], [("5BM-8", _box(100, 200, 334, 218))]) == ["5BM-8"]


def test_a_slanted_beam_is_one_too(monkeypatch):
    import math
    turn = lambda q: [[x * math.cos(0.6) - y * math.sin(0.6), x * math.sin(0.6) + y * math.cos(0.6)] for x, y in q]      # noqa: E731
    assert _drawn(monkeypatch, [("5BM-9", turn(STORED))], [("5BM-9", turn(_box(100, 200, 334, 218)))]) == []


# ── no flag is lost because a beam was read twice ──────────────────────────

def _drawing(stored, read, pipes):
    """The floor's drawing with these stored beams, these beams of its own reading, and a pipe at each of these places (all in inches)."""
    rows = [T.riser("2", f"ST-{k}", "storm", x, y, '6" ST UP&DN') for k, (x, y) in enumerate(pipes)]
    own = {"S2": {"beams": [{"mark": t, "polygon_s": [[x * T.PPI, y * T.PPI] for x, y in _box(*b)], "width_in": 30.0} for t, b in read], "unread": []}} if read else {}
    return T.build(rows, structure=[m for f in "123" for m in T.columns(f)] + [T.member("2", "beam", *b, tag=t) for t, b in stored], beams=own, rule={"add_in": 2.0})["2"]


def _flagged(d):
    """The places of the pipes that a line about a beam names."""
    nos = {n for t in d["trouble"] if t["kind"] == "beam" for n in t["of"]}
    return {tuple(s["at_pt"]) for s in d["sleeves"] if s["no"] in nos}


def test_a_hole_in_the_longer_reading_keeps_its_line_and_the_notes_say_the_ends_differ():
    d = _drawing([("2BM-9", (250, 180, 420, 210))], [("2BM-9", (250, 180, 600, 210))], [(520, 195)])
    assert [t["text"] for t in d["trouble"] if t["kind"] == "beam"] == ["Sleeve 1 is in beam 2BM-9."]
    assert sum(m["kind"] == "beam" for m in d["frame_members"]) == 1
    assert [n for n in d["notes"] if "2BM-9" in n and "15'-0\"" in n and "read twice" in n]
    assert "two_ends" not in str(d["frame_members"])


def test_an_end_piece_is_not_worth_a_note():
    d = _drawing([("2BM-9", (250, 180, 420, 210))], [("2BM-9", (250, 180, 430, 210))], [(520, 195)])
    assert not [n for n in d["notes"] if "read twice" in n]


def test_two_stored_spans_read_as_one_stay_two_and_the_gap_between_them_is_checked():
    d = _drawing([("2BM-9", (250, 180, 380, 210)), ("2BM-9", (420, 180, 560, 210))], [("2BM-9", (250, 180, 560, 210))], [(400, 195)])
    assert sum(m["kind"] == "beam" for m in d["frame_members"]) == 2 and len(_flagged(d)) == 1


def test_every_hole_flagged_with_either_reading_is_flagged_with_both():
    """Shorter, longer, shifted, partly over one another, a little wider, across, in line, of another mark: made-up pairs."""
    rnd = random.Random(29)
    lost, seen, one = [], 0, 0
    for turn in range(60):
        x0, x1 = rnd.uniform(200, 330), rnd.uniform(380, 640)
        y0 = rnd.uniform(160, 230)
        a = (x0, y0, x1, y0 + 24)
        e = lambda s: rnd.choice((0.0, rnd.uniform(-s, s)))               # noqa: E731
        b = {0: (x0 + e(150), y0 + e(2), x1 + e(150), y0 + 24 + e(2)), 1: (x1 + e(40), y0, x1 + 150, y0 + 24), 2: (x0 + 60, y0 - 90, x0 + 84, y0 + 110)}[rnd.choice((0, 0, 0, 0, 1, 2))]
        stored = [("2BM-9", a)] if rnd.random() < 0.7 else [("2BM-9", (x0, y0, (x0 + x1) / 2 - 8, y0 + 24)), ("2BM-9", ((x0 + x1) / 2 + 8, y0, x1, y0 + 24))]
        read = [(rnd.choice(("2BM-9", "2BM-9", "2BM-9", "2BM-8")), b)]
        pipes = [(rnd.uniform(150, 700), rnd.uniform(y0 - 6, y0 + 30)) for _ in range(9)] + [(q[i] + e(5), y0 + 12) for q in (a, b) for i in (0, 2)]
        pipes = [p for k, p in enumerate(pipes) if all(abs(p[0] - q[0]) > 14 for q in pipes[:k])]
        alone, own, both = (_flagged(d) for d in (_drawing(stored, [], pipes), _drawing([], read, pipes), _drawing(stored, read, pipes)))
        seen += len(alone | own)
        one += len(own - alone)
        lost += [(turn, stored, read, p) for p in (alone | own) - both]
    assert seen > 150 and one > 30                                        # the pairs do put holes in one reading only
    assert not lost
