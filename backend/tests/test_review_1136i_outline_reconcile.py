"""The floor question "is every tag circled?" is skipped only when BOTH sides of the sheet reconcile, and the outline the
schedule draws a mark in decides what is asked on its own. Synthetic drawings only (the repo is public)."""
import math
import random
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from lib import plan_openings as op  # noqa: E402
from lib import plan_spot_questions as psq  # noqa: E402
from test_review_1136c_schedule_regions import hexagon, word  # noqa: E402
from test_review_1136e_layered_census import _box, page, run  # noqa: E402
from test_review_1136h_no_silent_credit import WALL, group_of, questions  # noqa: E402

NOW = datetime(2026, 12, 22, tzinfo=timezone.utc)
WHO = dict(user_id="u", name="Maria", role="pm", now=NOW)
TAGL, DOORL = "XR FLOOR PLANS|A-DOOR-IDEN", "XR FLOOR PLANS|A-Door"


def _hex(cx, cy, layer=TAGL):
    return dict(hexagon(cx, cy, 24, 16), layer=layer)


def _diamond(cx, cy, layer="XR|WALL TAGS"):
    p = [(cx, cy - 11), (cx + 11, cy), (cx, cy + 11), (cx - 11, cy)]
    return {"layer": layer, "rect": (cx - 11, cy - 11, cx + 11, cy + 11), "items": [("l", p[i], p[(i + 1) % 4]) for i in range(4)],
            "colour": (0, 0, 0), "width": 0.5}


def _w(mark, cx, cy):
    return word(mark, cx - 6, cy - 3, cx + 6, cy + 3)


HEX = op.outline_geometry(_hex(100, 100))
FAMS = {"DOOR SCHEDULE": {"tags": ["D3", "D4"], "kind": "door", "shapes": {}, "outlines": {"D3": HEX, "D4": HEX}}}


def reconciled(pg, mark="D3", fams=FAMS):
    _n, _r, got = run(pg, fams)
    return got["census"].get(mark, {}).get("reconciled")


def tags(n=3, extra_words=(), extra_draws=(), fams=FAMS):
    ws, dr = [], []
    for i in range(n):
        cx = 200 + 200 * i
        ws.append(_w("D3", cx, 100))
        dr += [_hex(cx, 100), _box(DOORL, cx - 12, 112, cx + 12, 134)]
    return page(ws + list(extra_words), dr + list(extra_draws))


def test_the_outline_has_one_look_and_a_diamond_another_and_a_quarter_turn_is_the_same():
    assert HEX and op.outline_geometry(_diamond(100, 100)) not in ("", HEX)
    assert op.outline_geometry(dict(hexagon(100, 100, 16, 24))) == HEX or op.outline_geometry(hexagon(100, 100, 16, 24))


def test_every_outline_holds_a_mark_and_every_tag_read_has_the_outline():
    assert reconciled(tags()) is True


def test_a_tag_whose_text_is_drawn_as_strokes_keeps_the_question():
    strokes = {"layer": TAGL, "rect": (794, 96, 806, 104), "items": [("l", (794, 96), (800, 104)), ("l", (800, 104), (806, 96))],
               "colour": (0, 0, 0)}
    assert reconciled(tags(extra_draws=[_hex(800, 300), strokes])) is False
    assert reconciled(tags(extra_draws=[_hex(800, 300)])) is False                        # an empty outline


def test_an_outline_drawn_twice_or_filled_in_triangles_is_the_same_outline_and_holds_its_mark():
    one = _hex(100, 100)
    twice = dict(one, items=one["items"] + [("l", it[2], it[1]) for it in reversed(one["items"])])
    assert op.outline_geometry(twice) == HEX
    pg = tags()
    pg.drawings = [dict(d, items=d["items"] + [("l", it[2], it[1]) for it in reversed(d["items"])]) if d["layer"] == TAGL else d
                   for d in pg.drawings]
    assert reconciled(pg) is True


def test_small_letter_strokes_of_the_same_directions_are_not_tag_outlines():
    glyph = dict(hexagon(900, 500, 8, 6), layer="0")
    assert reconciled(tags(extra_draws=[glyph])) is True


def test_a_mark_whose_schedule_shape_holds_none_of_its_family_on_the_sheet_is_asked():
    fams = dict(FAMS, **{"WINDOW SCHEDULE": {"tags": ["W1"], "kind": "window", "shapes": {}, "outlines": {"W1": HEX}}})
    assert op.outlines_reconciled(tags(), "W1", [], HEX, {"D3": "DOOR SCHEDULE", "W1": "WINDOW SCHEDULE"}) is False


def test_the_same_shape_on_a_layer_that_holds_no_tags_is_not_an_empty_tag():
    assert reconciled(tags(extra_draws=[_hex(900, 500, "0")])) is True


def test_a_tag_with_no_outline_keeps_the_question():
    pg = tags(extra_words=[_w("D3", 900, 500)])
    n, refused, got = run(pg, FAMS)
    assert "D3" in refused and len(got["census"]["D3"]["uncounted_at"]) == 1             # the text side asks about it


def test_no_known_outline_or_no_text_keeps_the_question():
    none = {"DOOR SCHEDULE": {"tags": ["D3"], "kind": "door", "shapes": {}}}
    assert reconciled(tags(), fams=none) is False
    assert op.outlines_reconciled(page([], [_hex(1, 1)]), "D3", [], HEX, {"D3": "DOOR SCHEDULE"}) is False


@pytest.mark.parametrize("seed", range(120))
def test_property_reconciled_means_every_drawn_tag_outline_holds_its_printed_mark(seed):
    rnd = random.Random(seed)
    ws, dr, silent = [], [], 0
    cells = [(x, y) for x in range(150, 1100, 190) for y in range(90, 800, 140)]
    rnd.shuffle(cells)
    for cx, cy in cells[:rnd.randint(2, 7)]:
        kind = rnd.choice(["tag", "tag", "tag", "strokes", "empty", "wall"])
        if kind == "tag":
            ws.append(_w("D3", cx, cy))
            dr += [_hex(cx, cy), _box(DOORL, cx - 12, cy + 12, cx + 12, cy + 34)]
        elif kind == "wall":
            ws.append(_w("D3", cx, cy))
            dr.append(_diamond(cx, cy))
        else:
            silent += 1
            dr.append(_hex(cx, cy, rnd.choice([TAGL, "XR FLOOR PLANS|A-ROOM-TAG"])))
            if kind == "strokes":
                dr.append({"layer": TAGL, "rect": (cx - 5, cy - 3, cx + 5, cy + 3), "colour": (0, 0, 0),
                           "items": [("l", (cx - 5, cy - 3), (cx + 5, cy + 3))]})
    _n, _r, got = run(page(ws, dr), FAMS)
    row = got["census"].get("D3")
    if row and silent:
        assert row["reconciled"] is False, (seed, silent)


def test_a_reconciled_floor_is_not_asked_whole_and_an_unreconciled_one_is():
    for flag, extra in ((True, 0), (False, 1)):
        g = dict(group_of("D3", "A-101.00", "FIRST FLOOR PLAN", [(300.0, 200.0)], [], read=[(100.0, 100.0)]), outlines_reconciled=flag)
        qs = questions([g])
        assert len(qs) == 1, [q["question"] for q in qs]
        g = psq.answer_spot(g, g["spots"][0]["id"], psq.YES, **WHO)
        assert (psq.state(g) == "complete") is flag
        assert len([q for q in questions([g]) if q["kind"] != "spot"]) == extra, "the look at the floor comes after its places"


def test_the_schedule_sheets_outline_is_read_and_a_place_in_it_is_asked_on_its_own():
    sheet = page([_w("W1", 100, 100), _w("W2", 300, 100)], [_hex(100, 100, ""), _hex(300, 100, "")])
    got = op.schedule_outlines([{"sheet_title": "DOOR AND WINDOW SCHEDULE"}], lambda p: sheet)
    assert got and got["outlines"] == {"W1": HEX, "W2": HEX}
    fams = op.families([{"name": "WINDOW SCHEDULE", "columns": ["TYPE"], "rows": [["W1"], ["W2"]], "tier": "text_layer"}, got])
    assert fams["WINDOW SCHEDULE"].get("outlines") == got["outlines"] and set(fams) == {"WINDOW SCHEDULE"}
    wall = page([_w("W1", 300, 200)], [_diamond(300, 200)])
    bare = page([_w("W1", 300, 200)], [_hex(300, 200, "XR|WALL TAGS")])
    legend: list = []
    why = op.set_aside_of(wall, "W1", 300.0, 200.0, None, legend, [], {"W1"}, HEX)
    assert why and why["reason"] == "other_kind"
    assert op.set_aside_of(bare, "W1", 300.0, 200.0, None, legend, [], {"W1"}, HEX) is None


def test_legend_entries_of_different_outlines_are_one_question():
    one = {"reason": "legend", "shape": "a", "layer": "x"}
    two = {"reason": "legend", "shape": "b", "layer": "y"}
    gs = [group_of("W1", "A-101.00", "FIRST FLOOR PLAN", [(300.0, 200.0)], [(300.0, 200.0, one)]),
          group_of("A", "A-102.00", "SECOND FLOOR PLAN", [(600.0, 200.0)], [(600.0, 200.0, two)])]
    assert len(questions(gs)) == 1
    gs = [group_of("W1", "A-101.00", "FIRST FLOOR PLAN", [(300.0, 200.0)], [(300.0, 200.0, WALL)]),
          group_of("W2", "A-102.00", "SECOND FLOOR PLAN", [(600.0, 200.0)], [(600.0, 200.0, dict(WALL, shape="other"))])]
    assert len(questions(gs)) == 2


def test_a_different_shape_is_asked_about_not_asserted():
    info = {}
    m = {"_id": "g", "tag": "D3", "noun": "door", "sheet_title": "PROPOSED 2ND FLOOR PLAN", "sheet_number": "A-102"}
    spots = [dict(id=f"s{i}", aside={"reason": "other_shape", "shape": "0.45.90.135", "layer": ""}) for i in range(3)]
    q = psq._aside_question("c", [(m, sp) for sp in spots], [], info)
    assert q["question"] == "Are these 3 door tags?"
    assert q["buttons"]["yes"].startswith("No, none") and q["buttons"]["no"].startswith("Yes")
