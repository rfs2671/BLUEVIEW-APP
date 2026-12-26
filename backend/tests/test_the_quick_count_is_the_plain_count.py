"""The line-up asks how many points of one sheet lie near another at thousands of places. Most of that is told without a search; what is
told that way must be, number for number, what the search would have said - also for points exactly on the limit."""
import math
import os
import sys

import numpy as np
import pytest
from scipy.spatial import cKDTree

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from lib import plan_align, plan_lineup, plan_search, plan_sheet, plan_stroke_text  # noqa: E402


@pytest.mark.parametrize("seed", range(6))
def test_points_told_by_the_ground_are_counted_as_a_search_counts_them(seed):
    rng = np.random.default_rng(seed)
    r = float(rng.choice([0.75, 1.0, 1.5]))
    Q = np.round(rng.uniform(0, 300, (400, 2)) * 4) / 4              # on a lattice: many distances are exactly the limit
    P = np.concatenate([Q[:150] + rng.choice([0.0, r, -r], (150, 2)) * [1, 0], np.round(rng.uniform(-50, 350, (300, 2)) * 4) / 4])
    offs = np.concatenate([np.zeros((1, 2)), np.round(rng.uniform(-30, 30, (60, 2)) * 4) / 4, rng.uniform(-900, 900, (20, 2))])
    tree = cKDTree(Q)
    plain = [int(np.isfinite(tree.query(P + o, distance_upper_bound=r)[0]).sum()) for o in offs]
    assert plan_lineup.matched(tree, P, offs, r).tolist() == plain
    assert plan_lineup.matched(tree, P, offs[:2], r).tolist() == plain[:2]


def test_the_squares_say_what_the_distance_says():
    rng = np.random.default_rng(1)
    r = 1.5
    turn = rng.uniform(0, 2 * math.pi, 4000)
    near = r * (1 + rng.choice([0, 1e-16, -1e-16, 2.3e-16, 1e-12, -1e-12, 1e-6, -1e-6], 4000))
    xs, ys = [near * np.cos(turn), np.full(4000, 0.9)], [near * np.sin(turn), np.full(4000, 1.2)]
    seen = {(i, j): at.tolist() for i, j, at in plan_sheet._within(xs, ys, r)}
    assert seen == {(i, j): np.flatnonzero(np.hypot(xs[i], ys[j]) <= r).tolist() for i in (0, 1) for j in (0, 1)}


@pytest.mark.parametrize("seed", range(4))
def test_votes_never_written_out_have_the_peaks_of_the_votes_written_out(seed):
    rng = np.random.default_rng(seed)
    a = [np.round(rng.uniform(0, 900, 260), 2) for _ in (0, 1)]
    b = [np.concatenate([v[:120] + 37.5, np.round(rng.uniform(-100, 990, 170), 2)]) for v in a]
    apart = plan_align._peaks([plan_align._Apart(y, x) for x, y in zip(a, b)])
    written = plan_align._peaks(np.stack([(y[:, None] - x[None]).ravel() for x, y in zip(a, b)], 1))
    assert [tuple(p) for p in apart] == [tuple(p) for p in written]
    assert max(abs(v - 37.5) for v in apart[0]) < 1.0


def test_a_point_with_something_near_it_is_always_searched_for():
    rng = np.random.default_rng(3)
    f = object.__new__(plan_align.Features)
    f.corners = rng.uniform(0, 2000, (900, 2))
    t = (12.25, -7.5)
    P = np.concatenate([rng.uniform(-100, 2100, (5000, 2)), f.corners[:300] + t + rng.uniform(-1.2, 1.2, (300, 2))])
    d, _ = cKDTree(f.corners).query(P - t, distance_upper_bound=plan_align.reg.ANCHOR_MATCH_RADIUS_IN)
    looked = f.near("corners", P[:, 0], P[:, 1], t)
    assert np.isfinite(d).sum() > 100 and set(np.flatnonzero(np.isfinite(d))) <= set(looked.tolist())
    assert len(looked) < len(P) / 4


def test_what_is_held_of_the_records_is_only_for_that_list(monkeypatch):
    read = []
    monkeypatch.setattr(plan_search, "_cited_name", lambda v, was=plan_search._cited_name: read.append(v) or was(v))
    one = [{"record_type": "note", "file_name": "ALPHA 12.pdf", "quote": "x"}]
    two = [{"record_type": "note", "file_name": "BETA 9.pdf", "quote": "x"}]
    plain = plan_search.source_citations(one), plan_search.source_citations(two)
    held: dict = {}
    with plan_search.held_records(one, held):
        read.clear()
        assert [plan_search.source_citations(one) for _ in range(3)] == [plain[0]] * 3 and read.count("ALPHA 12.pdf") == 1
        assert plan_search.source_citations(two) == plain[1]
        assert plan_search.source_citations(one, [{"file_name": "GAMMA 7.pdf"}])[0] == ["ALPHA 12.pdf", "GAMMA 7.pdf"]
        assert plan_search.source_citations(one) == plain[0]          # what another source added is not kept with the records
    read.clear()
    assert plan_search.source_citations(one) == plain[0] and read


def test_a_letter_told_from_short_numbers_is_the_letter_the_full_ones_say(monkeypatch):
    rng = np.random.default_rng(5)
    T, asked = plan_stroke_text, []

    def drawn(ch, bend, wide):
        polys = [[(float(a), 21.0 - float(b)) for a, b in (q.split(",") for q in st.split())] for st in T._FONT[ch].split("|")]
        return [[(x * wide + bend * math.sin(y / 5.0) + float(rng.normal(0, 0.12)), y) for x, y in pl] for pl in polys]
    shapes = [drawn(ch, float(rng.uniform(-3, 3)), float(rng.uniform(0.6, 1.4))) for ch in T._FONT for _ in range(8)]
    quick = [T.letter(s)[0] for s in shapes]
    monkeypatch.setattr(T, "_told", lambda far: asked.append(1) or (False, None))
    assert quick == [T.letter(s)[0] for s in shapes] and asked
    assert None in quick and len(set(quick)) > 20
    for s in shapes[::9]:
        p, _ratio = T._unit(s)
        near = [(ch, q) for ch, (q, _r) in T._letters().items()]
        exact = T._far_all(p, near)
        assert max(abs(a - exact[ch]) for a, (ch, _q) in zip(T._about(p, "".join(ch for ch, _q in near)), near)) < T.ROUGH / 10


def test_two_letters_too_alike_for_short_numbers_are_left_to_the_full_ones():
    T = plan_stroke_text
    far = {"A": 0.030, "B": 0.2}
    assert T._told(far) == (True, "A")
    assert T._told({"A": 0.030, "B": 0.036}) == (True, None)
    assert T._told({"A": 0.030, "B": 0.030 + T.ROUGH})[0] is False                      # which is nearer
    assert T._told({"A": 0.030, "B": T.APART * 0.030 + 0.004})[0] is False              # alike or not
    assert T._told({"A": 0.030, "B": 0.031, "C": 0.030 + T.ROUGH})[0] is False          # B is too near A, but C may be the nearest
    assert T._told({"A": T.NEAR, "B": 0.5})[0] is False                                 # near enough or not
    assert T._told({"A": T.NEAR + 0.001, "B": 0.5}) == (True, None)
