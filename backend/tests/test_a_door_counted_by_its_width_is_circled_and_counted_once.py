"""A door counted by the width printed at it is a counted door: its tag has a green circle, the question says so, a tap on it adds nothing, and an
answer that named it by its mark does not count it a second time. Synthetic records only."""
import asyncio
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import spot_post  # noqa: E402
import test_review_1139b_sheet_checks as W  # noqa: E402
import test_review_1139b_tag_outlines as O  # noqa: E402
from lib import plan_openings as op  # noqa: E402
from lib import plan_sheet_check as sc  # noqa: E402
from lib import plan_spot_questions as psq  # noqa: E402

T, server = W.T, W.server
OVALS = [(500.0, 400.0, '36"'), (620.0, 400.0, '30"')]


def _with_widths(item):
    led = {"sheet": item["sheet"], "track": "filed", "widths": [{"x": x, "y": y, "text": t, "box": [x - 11, y - 6, x + 11, y + 6]} for x, y, t in OVALS]}
    return sc.with_widths([item, {"kind": "other", "ledger": [led]}])[0]


def _world(**k):
    return W.World(_with_widths(W._item(**{"places": (), "unlearned": (T.FAMILY,), "reads": ((100.0, 100.0, "D36"),), **k})))


def _tap(w, x, y, box=None):
    cid = w.doc()["_id"]

    class Pg:
        width, height = 1000, 800

        def close(self):
            pass

    async def pdf(*a, **k):
        return "x"
    body = server.SpotMissing(group_id=cid, taps=[{"x": x / 1000, "y": y / 800}], seen=spot_post.circled(w.db, cid, "complete", ""))
    with patch("lib.plan_page.open_page", lambda *a, **k: Pg()), patch.object(server, "_spot_pdf", pdf), \
            patch("lib.plan_openings.tag_outline_at", lambda *a, **k: box):
        return w.run(lambda: server.tap_missing_tags(T.PID, body, current_user=T.MARIA))


def test_every_width_tag_is_circled_and_the_words_say_it():
    w = _world()
    at = {(x, y): what for x, y, what in psq.floor_marks([], w.doc())[0]}
    assert at[(100.0, 100.0)] == "door" and all(at[(x, y)] == psq.WIDTH_TAG for x, y, _t in OVALS)
    q = next(q for q in w.questions() if q["group_id"] == w.doc()["_id"])
    assert 'every door counted by the width printed at it (30", 36", a small circle)' in q["help"] and "Green circles: every counted door tag" in q["help"]
    assert "Blue circles" not in q["help"]                                  # there is no window on this floor
    assert q["circles_say"] and q["circles_say"] in q["help"]


def test_a_tap_on_a_width_tag_is_a_door_counted_already():
    w = _world()
    for x, y, _t in OVALS:
        assert _tap(w, x + 2, y + 1) == {"added": 0, "reopened": 0, "already": 1}
    assert _tap(w, 800.0, 600.0)["added"] == 1


@pytest.mark.parametrize("dx,dy", [(0, 0), (4, 2), (12, 8)])
def test_a_mark_named_on_a_width_tag_is_not_a_second_door(dx, dy):
    w = _world()
    before = {ln.tag: ln.qty for ln in w.lines()}
    mark = next(t for t in T.TAGS if any(k.replace("Type ", "") == t for k in before))
    name = next(k for k in before if k.replace("Type ", "") == mark)
    old = {"id": "p1", "families": [T.FAMILY], "words": "", "tapped": True, "answer": "yes", "mark": mark, "answered_by_name": "Ann"}
    w.doc()["places"] = [dict(old, x=OVALS[0][0] + dx, y=OVALS[0][1] + dy)]
    assert {ln.tag: ln.qty for ln in w.lines()} == before
    said = [n for n in sc.not_counted([w.doc()]) if n.get("mark") == mark]
    assert said and "counts this door by the width printed at it" in said[0]["why"] and '36"' in said[0]["why"]
    w.doc()["places"] = [dict(old, x=800.0, y=600.0)]                       # a door that stands elsewhere is one more door
    assert {ln.tag: ln.qty for ln in w.lines()}[name] == before[name] + 1


def test_an_answer_given_before_the_circles_stands():
    plain = W.World(W._item(places=(), unlearned=(T.FAMILY,), reads=((100.0, 100.0, "D36"),))).doc()
    now = _world().doc()
    now["completeness"] = {"answer": "all_marked", "tags": sc.signature(plain)}
    assert sc.floor_answer(now) == "all_marked"
    now["completeness"] = {"answer": "all_marked", "tags": sc.signature(dict(plain, reads=[]))}
    assert sc.floor_answer(now) is None


def test_a_finger_on_a_width_does_not_catch_the_sign_beside_it():
    pg = O.page([O.mark_word('36"', 400, 300), O.mark_word("EXIT", 418, 300)], [O.outline("pill", 418, 300)])
    box = op.tag_outline_at(pg, 402.0, 300.0)
    assert box is None or box[0] < 400 < box[2] and not box[0] < 418 < box[2]
    assert op.tag_outline_at(pg, 418.0, 300.0)[0] > 400                     # the sign itself is still found under a finger on it


def test_a_window_table_on_a_sheet_of_doors_and_windows_is_of_windows():
    assert psq.noun("WINDOW SCHEDULE - DOOR & WINDOW SCHEDULE") == "window"
    assert psq.noun("DOOR SCHEDULE - DOOR & WINDOW SCHEDULE") == "door"
