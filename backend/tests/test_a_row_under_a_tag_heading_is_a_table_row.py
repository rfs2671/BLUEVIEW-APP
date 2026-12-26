"""A mark in a ruled table under the heading TAG is a row of that table: it is not asked about, it is named with its reason, and a person can still count it.
With one of its two facts gone (the ruled, headed grid; no tag outline round it) it is asked. Synthetic drawings only."""
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import test_review_1139b_tag_outlines as O  # noqa: E402
import test_review_1139c_lookalikes as L  # noqa: E402
from lib import plan_lookalikes as la  # noqa: E402
from test_review_1136c_schedule_regions import word  # noqa: E402

X, Y = L.X, L.Y


def _rule(*p):
    (x0, y0), (x1, y1) = p
    return {"items": [("l", (x0, y0), (x1, y1))], "rect": (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)), "layer": "G-ANNO", "filled": False, "colour": (0, 0, 0), "width": 0.4}


def table(rows=2, head="TAG", ruled=True, outline=None):
    """one mark on every row, with its size beside it, and a door drawn close by: nothing but the grid and the missing outline says what it is"""
    ws, dr = [], [L.door(X + 40, Y + 14 * rows)]
    for r, mark in enumerate([head] + ["D3"] * rows):
        cy = Y + 14 * r
        ws += [word(mark, X - 6, cy - 2.5, X + 6, cy + 2.5), word("SIZE" if not r else "157", X + 40, cy - 2.5, X + 55, cy + 2.5)]
    if ruled:
        dr += [_rule((X - 30, Y - 7 + 14 * r), (X + 90, Y - 7 + 14 * r)) for r in range(rows + 2)]
        dr += [_rule((x, Y - 7), (x, Y - 7 + 14 * (rows + 1))) for x in (X - 30, X + 25, X + 90)]
    if outline:
        dr.append(O.outline(outline, X, Y + 14, layer=L.TAGL))
    return ws, dr


@pytest.mark.parametrize("kind", L.KINDS)
@pytest.mark.parametrize("rows", [2, 3, 5])
def test_the_rows_are_named_and_not_asked_about(kind, rows):
    ws, dr, _at = L.real(kind)
    w, d = table(rows)
    counted, open_, excused, _res = L.run([(ws + w, dr + d)])
    assert counted["A-100"] == {"D3": 4} and not open_["A-100"], (open_, excused)
    got = excused["A-100"]
    assert len(got) == rows and all(e["proof"] == "table" and "TAG" in e["excused"] and "ruled table" in e["excused"] for e in got)


@pytest.mark.parametrize("k", [dict(ruled=False), dict(head="KITCHEN"), dict(outline="same")])
def test_one_fact_alone_is_asked(k):
    ws, dr, _at = L.real("pill")
    if k.get("outline"):
        k = dict(k, outline="pill")
    w, d = table(**k)
    _counted, open_, excused, res = L.run([(ws + w, dr + d)])
    here = [e for e in excused["A-100"] if abs(e["y"] - (Y + 14)) < 2]
    assert not here, here


def test_a_real_tag_is_never_a_row():
    ws, dr, at = L.real("pill", n=6)
    pg = L.page(ws + table()[0], dr + table()[1])
    assert all(la.headed_row(pg, x, y) is None for x, y in at) and la.headed_row(pg, X, Y + 14) == "TAG" and la.headed_row(pg, X, Y) is None
