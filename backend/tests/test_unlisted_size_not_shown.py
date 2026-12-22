"""A tag no schedule lists whose every printed place is a read tag gets its own row with the size "not shown" (W1A); two
different printed sizes, or one place that is not a read tag, still leave it refused. Synthetic drawings only (the repo is
public)."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from lib import plan_openings as op  # noqa: E402
from lib import plan_unlisted_tags as pun  # noqa: E402
from test_review_1136c_schedule_regions import hexagon, word  # noqa: E402
from test_review_1136e_layered_census import page, run  # noqa: E402
from test_review_1136i_outline_reconcile import FAMS, _hex, _w, tags  # noqa: E402
from test_unlisted_tags_counted import SHEETS, _health, _run  # noqa: E402


def _sym(x, y, m="W1A", shape="hex"):
    return {"text": m, "box": (x - 12, y - 8, x + 12, y + 8), "shape": shape, "table": False}


def _page(n=3, extra=()):
    ws = [_w("W1A", 200 + 200 * i, 300) for i in range(n)] + list(extra)
    return page(ws, [_hex(200 + 200 * i, 300) for i in range(n)])


def _proof(pg, syms):
    return pun.prove_page(pg, syms, ["W1A"], {})["W1A"]


def test_every_place_a_read_tag_is_counted_with_no_size():
    r = _proof(_page(), [_sym(200 + 200 * i, 300) for i in range(3)])
    assert (r["proven"], r["size"], r["why"]) == (3, None, None)
    assert len(r["places"]) == 3


def test_a_place_with_no_tag_symbol_leaves_it_refused():
    r = _proof(_page(extra=[_w("W1A", 900, 500)]), [_sym(200 + 200 * i, 300) for i in range(3)])
    assert r["why"] and r["size"] is None


def test_two_shapes_leave_it_refused():
    r = _proof(_page(), [_sym(200, 300), _sym(400, 300), _sym(600, 300, shape="diamond")])
    assert r["why"]


def test_two_different_sizes_over_the_sheets_refuse_and_a_sheet_with_none_is_not_shown():
    assert pun.one_size([{"size": [18, 84]}, {"size": [24, 84]}]) == (False, None)
    assert pun.one_size([{"size": [18, 84]}, {"size": None}]) == (True, None)
    assert pun.one_size([{"size": [18, 84]}, {"size": [18, 84]}]) == (True, (18, 84))


def test_the_row_says_the_size_is_not_shown():
    hs = [_health(s, n) for s, (_w_, n) in SHEETS.items()]
    for h in hs:
        h["proven"]["size"] = None
    ctx = _run(hs)
    assert ctx.refused == []
    (b,) = [ln for ln in ctx.out if ln.scope == "Building"]
    assert b.qty == 56 and b.tag == "S18 (size not shown)"
    assert b.sentence == "S18, size not shown, 56, counted from the plans. Not in the door schedule: ask the architect for the type."
    assert pun.sentence("W1A", None, 4, ["2"], "window").startswith("W1A (size not shown): 4 windows")


def test_a_layered_plan_gives_the_same_proof_for_tags_drawn_like_the_scheduled_ones():
    pg = tags(extra_words=[_w("D9", 300, 400), _w("D9", 500, 400)], extra_draws=[_hex(300, 400), _hex(500, 400)])
    _n, _r, got = run(pg, FAMS)
    assert got["unlisted"]["D9"]["proven"] == 2 and got["unlisted"]["D9"]["size"] is None
    f = op._unlisted_fields(got, "D9", {"page_number": 1})
    assert f["proven"]["count"] == 2 and f["proven"]["size"] is None


def test_a_layered_plan_that_prints_it_once_more_with_no_outline_is_not_proven():
    pg = tags(extra_words=[_w("D9", 300, 400), _w("D9", 800, 600)], extra_draws=[_hex(300, 400)])
    _n, _r, got = run(pg, FAMS)
    assert "D9" not in got.get("unlisted", {})
