"""The sleeve drawing puts the beams it reads itself beside those the structural reading stored. One beam both have is there once, also when one of the
two reads its end a little further on (into the hook of a bar); two beams of one mark are two. Made-up beams only."""
from types import SimpleNamespace

import pytest

from lib import plan_sleeve_places as P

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
